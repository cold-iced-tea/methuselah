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
import math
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
MAX_CHOICES_PER_PERSON = 16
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

SKILL_TO_VENTURE = {
    "galley-craft": ("food", "Broth Stall", "wanjiru-counter", 38, True),
    "hull-and-seals": ("yard", "Seal Bench", "repair-yard", 52, False),
    "vacuum-operations": ("salvage", "Salvage Skiff", "berths-north", 50, False),
    "bot-maintenance": ("bots", "Bot Workshop", "old-company-decks-1", 48, False),
    "courier-craft": ("courier", "Courier Squad", "docks-concourse", 38, False),
    "brokerage-and-escrow": ("claims", "Broker Desk", "claims-exchange", 56, False),
    "manifest-and-ledger": ("hiring", "Freight Desk", "hiring-hall", 42, False),
    "spin-ward-care": ("clinic", "Recovery Bay", "clinic-spinning-ward", 50, False),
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

        # Macro state
        self.belt_demand = 1.0  # driven by seasonal wave + random shocks
        self.emergency_levy = False
        self.emergency_levy_days = 0
        self.next_venture_id = 1
        self.ventures_founded_total = 0
        self.buyouts_total = 0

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
        self.layoffs_total = 0
        self.illness_month = 0
        self.monthly_history: list[dict[str, Any]] = []
        self.tracked_ids: list[str] = []
        self.tracked_logs: dict[str, list[str]] = {}
        self.tracked_owner_draws: dict[str, int] = {}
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

        self.goods = {
            "water": Good(
                id="water", name="Water & Propellant", unit="t",
                stock=int(5000 * s), price=24, base_price=24,
                target_days=10, import_price=36,
                made_per_day=int(480 * s), used_per_day=int(460 * s),
            ),
            "food": Good(
                id="food", name="Food & Vat Protein", unit="meal",
                stock=int(11000 * s), price=6, base_price=6,
                target_days=11, import_price=9,
                made_per_day=int(810 * s), used_per_day=int(950 * s),
            ),
            "parts": Good(
                id="parts", name="Parts & Spares", unit="unit",
                stock=int(580 * s), price=40, base_price=40,
                target_days=10, import_price=58,
                made_per_day=int(40 * s), used_per_day=int(46 * s),
            ),
            "power": Good(
                id="power", name="Power", unit="MWh",
                stock=int(2400 * s), price=10, base_price=10,
                target_days=4, import_price=28,
                made_per_day=int(560 * s), used_per_day=int(560 * s),
            ),
        }

        emp_specs = [
            ("occator-refinery", "Occator Ice Refinery", "tram-gate-occator", "refinery",
             "zero-g-rigging", "adaeze-rao", int(36000 * s), 64, 0.11, 10, False, 16),
            ("ceres-power", "Ceres Solar & Fusion Grid", "air-plant-annex", "power",
             "life-support", None, int(20000 * s), 58, 0.06, 5, False, 10),
            ("ceres-vats", "Algae & Vat Cooperative", "inner-rings-commons", "vats",
             "galley-craft", None, int(22000 * s), 44, 0.095, 8, True, 0),
            ("wanjiru-counter", "Wanjiru's Counter", "wanjiru-counter", "food",
             "galley-craft", "wanjiru-lindqvist", int(14000 * s), 38, 0.055, 4, True, 0),
            ("ishaan-air-plant", "Air Plant & Scrubbers", "air-plant-annex", "air",
             "life-support", "ishaan-okafor", int(18000 * s), 54, 0.06, 6, False, 0),
            ("ceres-council", "Ceres Council & Civic Works", "outer-rings-terrace", "council",
             "civic-records", "kofi-venkataraman", int(38000 * s), 66, 0.025, 3, False, 0),
            ("civic-registry", "Civic Registry", "civic-registry", "registry",
             "civic-records", "mirembe-castellanos", int(12000 * s), 56, 0.02, 2, False, 0),
            ("repair-yard", "Solis Repair Yard", "repair-yard", "yard",
             "hull-and-seals", "petra-solis", int(24000 * s), 62, 0.10, 8, False, 0),
            ("port-office", "Port Office & Berths", "port-office", "port",
             "manifest-and-ledger", "meera-bhatt", int(22000 * s), 56, 0.05, 4, False, 0),
            ("hiring-hall", "Okonkwo Hiring & Freight", "hiring-hall", "hiring",
             "cargo-handling", "chidi-okonkwo", int(18000 * s), 38, 0.10, 8, False, 0),
            ("claims-exchange", "Claims Exchange", "claims-exchange", "claims",
             "brokerage-and-escrow", "farid-mensah", int(16000 * s), 62, 0.03, 3, False, 0),
            ("clinic-spinning-ward", "Spinning Ward Clinic", "clinic-spinning-ward", "clinic",
             "spin-ward-care", "sunniva-achebe", int(18000 * s), 56, 0.05, 4, False, 0),
            ("deck-housing", "Old Company Decks", "old-company-decks-3", "housing",
             "station-stewardship", None, int(24000 * s), 36, 0.04, 3, False, 20),
            ("ring-housing", "Ring Housing Trust", "middle-rings-plaza", "housing",
             "station-stewardship", None, int(24000 * s), 42, 0.04, 3, False, 18),
            ("emeka-bots", "Deck 1 Bot Rental Bay", "old-company-decks-1", "bots",
             "bot-maintenance", "emeka-sorensen", int(13000 * s), 54, 0.03, 2, False, 0),
            ("amara-couriers", "Inter-Ring Couriers", "docks-concourse", "courier",
             "courier-craft", "amara-ndiaye", int(10000 * s), 40, 0.03, 2, False, 0),
            ("salvage-second-thought", "Second Thought Salvage", "berths-north", "salvage",
             "vacuum-operations", "sanaa-haddad", int(12000 * s), 50, 0.004, 1, False, 0),
            ("shipping-lines", "Belt Hauler Operations", "berths-north", "shipping",
             "zero-g-rigging", "ibrahim-soro", int(24000 * s), 48, 0.024, 3, False, 0),
            ("ceres-credit", "Ceres Credit Union", "middle-rings-plaza", "credit",
             "manifest-and-ledger", None, int(20000 * s), 52, 0.006, 2, False, 0),
        ]
        for (eid, name, place, kind, skill, owner, cash, wage, share, min_st, meal, earth_pct) in emp_specs:
            target = max(min_st, int(round(target_residents * share)))
            self.employers[eid] = Employer(
                id=eid, name=name, place=place, kind=kind, skill_id=skill,
                owner_id=owner, cash=cash, wage=wage, base_wage=wage,
                target_staff=target, min_staff=min_st, includes_meal=meal,
                earth_owned_pct=earth_pct,
                equipment_health=88 + self.rng.randint(0, 12),
            )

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
                goal_peak_savings=rdef.money,
            )
            self.people[p.id] = p
            self._people_order.append(p.id)
            if emp_id:
                self.employers[emp_id].staff += 1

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
                money = self.rng.randint(1800, 5600)
            elif home == "middle-rings-plaza":
                money = self.rng.randint(550, 2000)
            elif home == "inner-rings-commons":
                money = self.rng.randint(240, 1000)
            else:
                money = self.rng.randint(80, 480)

            n_skills = 1 if self.rng.random() < 0.6 else 2
            skills_map = {}
            for _ in range(n_skills):
                sid = self.rng.choice(skill_ids)
                skills_map[sid] = self.rng.randint(180, 620)

            emp_id = None
            wage = 0
            job_title = None
            work_place = None
            if self.rng.random() < 0.87:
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
                        ties.append([other, "neighbor", self.rng.randint(8, 40)])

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
                goal_peak_savings=money,
            )
            self.people[pid] = p
            self._people_order.append(pid)

        for e in self.employers.values():
            if e.staff > e.target_staff:
                e.target_staff = e.staff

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
        self.tracked_owner_draws = {pid: 0 for pid in self.tracked_ids}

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
            if payee in self.employers and reason not in (
                "deposit", "loan-repayment", "council-budget", "business-investment", "buyout-capital",
            ):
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

    def _emit(self, kind: str, place: str, people: list[str], employers: list[str], text: str) -> None:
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

    def _note_choice(self, p: Person, reason: str, tag: str = "") -> None:
        p.choices.append([self.day, reason])
        if len(p.choices) > MAX_CHOICES_PER_PERSON:
            del p.choices[0]
        if p.id in self.tracked_logs and len(self.tracked_logs[p.id]) < 24:
            if tag == "owner-draw":
                cnt = self.tracked_owner_draws.get(p.id, 0)
                if cnt >= 2:
                    return
                self.tracked_owner_draws[p.id] = cnt + 1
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
        self.cpu_seconds += time.perf_counter() - self._adv_t0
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
    # Ships (permanent crew, hired hands, real mechanical/yard delays)
    # ------------------------------------------------------------------
    def _tick_ships(self, total_min: int) -> None:
        for ship in self.ships.values():
            if ship.state == "docked" and total_min >= ship.next_depart_min:
                self._try_depart_ship(ship, total_min)
            elif ship.state == "outbound" and total_min >= ship.state_until_min:
                ship.state = "away"
                ship.state_until_min = ship.arrive_min - MINUTES_PER_DAY
            elif ship.state == "away" and total_min >= ship.state_until_min:
                # Possible inbound mechanical delay when spare parts are scarce
                delay_days = self._check_ship_delay(ship, inbound=True)
                if delay_days > 0:
                    ship.arrive_min += delay_days * MINUTES_PER_DAY
                    ship.delayed_days += delay_days
                    ship.state_until_min = ship.arrive_min - MINUTES_PER_DAY
                    self._emit(
                        "ship", ship.berth, list(ship.crew_ids) + list(ship.hired_hand_ids), [],
                        f"{ship.name} reported a drive fault inbound, delaying arrival by {delay_days} days.",
                    )
                else:
                    ship.state = "inbound"
                    ship.state_until_min = ship.arrive_min
            elif ship.state == "inbound" and total_min >= ship.state_until_min:
                self._arrive_ship(ship, total_min)

    def _check_ship_delay(self, ship: Ship, inbound: bool) -> int:
        yard = self.employers["repair-yard"]
        risk = 0.14 if inbound else 0.16
        if yard.status != "open" or yard.equipment_health < 70:
            risk += 0.22
        if self.goods["parts"].stock < int(self.goods["parts"].used_per_day * 4):
            risk += 0.18
        if self.rng.random() < risk:
            return self.rng.randint(3, 11)
        return 0

    def _try_depart_ship(self, ship: Ship, total_min: int) -> None:
        # Departure delay from yard backlog, parts shortage, or mechanical fault
        delay_days = self._check_ship_delay(ship, inbound=False)
        if delay_days > 0 and ship.delayed_days < 21:
            ship.next_depart_min = total_min + delay_days * MINUTES_PER_DAY
            ship.state_until_min = ship.next_depart_min
            ship.delayed_days += delay_days
            self._emit(
                "ship", ship.berth, list(ship.crew_ids), ["repair-yard"],
                f"{ship.name} held at {self.places[ship.berth].name} for {delay_days} days awaiting repairs and clearance.",
            )
            return
        ship.delayed_days = 0
        self._depart_ship(ship, total_min)

    def _depart_ship(self, ship: Ship, total_min: int) -> None:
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

        for cid in ship.crew_ids:
            p = self.people.get(cid)
            if p and p.doing != "away":
                p.doing = "away"
                p.ship_id = ship.id
                p.to = None
                p.arrive_min = None

        water = self.goods["water"]
        reserve = int(water.used_per_day * 7)
        cargo_cap = int(95 * self.scale) if ship.kind == "scheduled" else int(35 * self.scale)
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
        ship.delayed_days = 0

        water_contract_price = max(18, int(round(self.goods["water"].base_price * self.belt_demand)))
        if ship.cargo_water > 0:
            self._transfer(OFF_STATION, "occator-refinery", ship.cargo_water * water_contract_price, "water-export")
            ship.cargo_water = 0

        ship_emp = self.employers["salvage-second-thought" if ship.id == "second-thought" else "shipping-lines"]
        if ship.id == "second-thought":
            salvage_parts = int(14 * self.scale) + self.rng.randint(2, 12)
            self._produce_good("parts", salvage_parts)
            salvage_cash = int(2400 * self.scale * self.belt_demand) + self.rng.randint(300, 1000)
            self._transfer(OFF_STATION, ship_emp.id, salvage_cash, "salvage")
            if ship_emp.status == "failed" and ship_emp.cash >= ship_emp.wage * 6:
                ship_emp.status = "open"
                ship_emp.loss_days = 0
            msg = f"{ship.name} returned with {salvage_parts} salvaged parts and {salvage_cash} scrip in salvage fees."
        else:
            freight_rev = int((1600 if ship.kind == "scheduled" else 1350) * self.scale * self.belt_demand)
            self._transfer(OFF_STATION, ship_emp.id, freight_rev, "freight")
            berth_fee = int(260 * self.scale)
            self._transfer(OFF_STATION, "port-office", berth_fee, "berth-fee")
            msg = f"{ship.name} docked at {self.places[ship.berth].name} after completing its voyage."

        for cid in ship.crew_ids:
            p = self.people.get(cid)
            if p:
                p.ship_id = None
                p.doing = "leisure"
                p.place = ship.berth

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
            if paid < ship.open_berth_pay and ship.id != "patient-margin":
                paid += self._transfer(OFF_STATION, p.id, ship.open_berth_pay - paid, "voyage-pay")
            self._note_choice(
                p,
                f"Returned on {ship.name} and collected {paid} scrip of {ship.open_berth_pay} promised voyage pay.",
            )

        self._emit("ship", ship.berth, ship.crew_ids + released_hands, [ship_emp.id], msg)

    # ------------------------------------------------------------------
    # Daily Economy Tick
    # ------------------------------------------------------------------
    def _tick_day(self, dow: int) -> None:
        # Update Belt demand (seasonal orbit cycle + bounded random walk shock)
        seasonal = 1.0 + 0.16 * math.sin(2.0 * math.pi * self.day / 180.0)
        shock = self.rng.uniform(-0.04, 0.04)
        self.belt_demand = max(0.60, min(1.38, 0.85 * self.belt_demand + 0.15 * seasonal + shock))
        if self.rng.random() < 0.015:
            # Sudden Belt slowdown or convoy surge (real orbital/market swing)
            delta = self.rng.choice((-0.18, 0.16))
            self.belt_demand = max(0.55, min(1.42, self.belt_demand + delta))
            kind_txt = "slumped" if delta < 0 else "surged"
            self._emit("market", "port-office", [], [], f"Off-station Belt demand {kind_txt} to {self.belt_demand:.2f}x normal.")

        for g in self.goods.values():
            g.made_today = 0
            g.used_today = 0
            g.shortage_today = False
        for e in self.employers.values():
            e.revenue_today = 0
            e.payroll_today = 0

        self._deliver_pending_imports()
        self._tick_equipment_wear()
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

        if self.day % 15 == 10:
            self._run_business_dynamics()

        if self.day % 30 == 0:
            self._run_capital_reinvestment()
            self._pay_profit_bonuses()
            self._pay_owner_draws()
            self._pay_earth_dividends()
            self._pay_remittances()
            self._pay_deposit_interest()

    def _effective_staff(self, eid: str) -> float:
        e = self.employers[eid]
        if e.status == "failed" or e.staff <= 0:
            return 0.0
        eq_mult = 0.5 + 0.5 * (e.equipment_health / 100.0)
        return float(e.staff) * (0.75 if e.hours_cut else 1.0) * eq_mult * e.productivity_bonus

    def _tick_equipment_wear(self) -> None:
        if self.day % 7 != 1:
            return
        for e in self.employers.values():
            if e.status == "failed" or e.kind not in ("refinery", "power", "vats", "yard", "air", "bots", "clinic"):
                continue
            wear = self.rng.randint(2, 6)
            e.equipment_health = max(25, e.equipment_health - wear)
            # Breakdown risk rises sharply as equipment wears below 72%
            if e.equipment_health < 72 and self.rng.random() < (75 - e.equipment_health) * 0.009:
                parts_need = max(2, int(round(3.5 * self.scale)))
                got = self._consume_good("parts", parts_need)
                if got > 0:
                    self._transfer(e.id, "repair-yard", got * self.goods["parts"].price, "parts-buy")
                if got >= parts_need:
                    e.equipment_health = min(96, e.equipment_health + 18)
                    self._emit(
                        "breakdown", e.place, [], [e.id],
                        f"{e.name} replaced a failed assembly using {got} spare parts.",
                    )
                else:
                    e.equipment_health = max(20, e.equipment_health - 12)
                    self._emit(
                        "breakdown", e.place, [], [e.id],
                        f"{e.name} suffered a breakdown short of parts (health {e.equipment_health}%).",
                    )
            elif e.equipment_health < 82 and e.cash >= self.goods["parts"].price * 4:
                got = self._consume_good("parts", max(1, int(round(2 * self.scale))))
                if got > 0:
                    self._transfer(e.id, "repair-yard", got * self.goods["parts"].price, "parts-buy")
                    e.equipment_health = min(100, e.equipment_health + 10)

    def _deliver_pending_imports(self) -> None:
        for g in self.goods.values():
            if g.pending_import_qty > 0 and self.day >= g.pending_import_day:
                # Small chance of late orbital transfer (no free magic arrivals)
                if self.rng.random() < 0.14:
                    delay = self.rng.randint(3, 8)
                    g.pending_import_day += delay
                    self._emit(
                        "ship", "port-office", [], [],
                        f"Incoming {g.name} shipment slipped {delay} days due to transfer delay.",
                    )
                else:
                    qty = g.pending_import_qty
                    g.pending_import_qty = 0
                    g.pending_import_day = -1
                    self._produce_good(g.id, qty)

    def _throttle_factor(self, good_id: str, max_days: float) -> float:
        g = self.goods[good_id]
        cap = max(1.0, g.used_per_day * max_days)
        ratio = g.stock / cap
        if ratio >= 1.0:
            return 0.15
        if ratio >= 0.85:
            return max(0.35, (1.0 - ratio) / 0.15)
        return 1.0

    def _run_production_and_trade(self) -> None:
        s = self.scale
        docked_ships = sum(1 for sh in self.ships.values() if sh.state == "docked")
        ship_mult = 0.75 + 0.08 * docked_ships
        demand_mult = self.belt_demand * ship_mult

        deck_res = 0
        ring_res = 0
        for p in self.people.values():
            if p.home.startswith("old-company"):
                deck_res += 1
            elif p.home in ("inner-rings-commons", "middle-rings-plaza", "outer-rings-terrace"):
                ring_res += 1

        # 1. Power grid: smooth proportional dispatch matching rolling demand + battery target
        pwr_emp = self.employers["ceres-power"]
        if pwr_emp.status != "failed":
            power = self.goods["power"]
            max_cap = max(120, int(self._effective_staff("ceres-power") * 28))
            target_batt = max(int(800 * s), power.used_per_day * power.target_days)
            desired = int(round(power.used_per_day + (target_batt - power.stock) / 2.5))
            dispatch = _clamp(desired, int(max_cap * 0.25), max_cap)
            load_frac = dispatch / max(1, max_cap)
            parts_need = max(1, int(round(self._effective_staff("ceres-power") * 0.11 * max(0.5, load_frac))))
            parts_got = self._consume_good("parts", parts_need)
            if parts_got > 0:
                self._transfer(pwr_emp.id, "repair-yard", parts_got * self.goods["parts"].price, "parts-buy")
            ratio = 0.65 + 0.35 * (parts_got / parts_need)
            self._produce_good("power", int(round(dispatch * ratio)))

        # 2. Parts fabrication (covers ~75% of station upkeep; salvage + imports fill the rest)
        yard = self.employers["repair-yard"]
        if yard.status != "failed":
            st_full = self._effective_staff("repair-yard")
            throttle = self._throttle_factor("parts", 12.2) if self.goods["parts"].price <= self.goods["parts"].base_price else 1.0
            st = st_full * max(0.35, throttle)
            pwr_need = max(1, int(st * 1.15))
            pwr_got = self._consume_good("power", pwr_need)
            if pwr_got > 0:
                self._transfer(yard.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
            ratio = 0.60 + 0.40 * (pwr_got / pwr_need)
            self._produce_good("parts", int(round(st * 0.78 * ratio)))
            # Off-station ship repair sized honestly to 500-person yard & docked traffic
            rep_rev = int(st_full * 46 * demand_mult)
            self._transfer(OFF_STATION, yard.id, rep_rev, "ship-repair")

        # 3. Water & Propellant (Occator Ice Refinery)
        ref = self.employers["occator-refinery"]
        if ref.status != "failed":
            st_full = self._effective_staff("occator-refinery")
            throttle = self._throttle_factor("water", 12.5) if self.goods["water"].price <= self.goods["water"].base_price else 1.0
            st = st_full * max(0.35, throttle)
            pwr_need = max(1, int(st * 1.7))
            parts_need = max(1, int(round(st * 0.18)))
            pwr_got = self._consume_good("power", pwr_need)
            parts_got = self._consume_good("parts", parts_need)
            if pwr_got > 0:
                self._transfer(ref.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
            if parts_got > 0:
                self._transfer(ref.id, "repair-yard", parts_got * self.goods["parts"].price, "parts-buy")
            ratio = 0.55 + 0.22 * (pwr_got / pwr_need) + 0.23 * (parts_got / parts_need)
            self._produce_good("water", int(st * 8.6 * ratio))

            # Realistic Belt tanker demand for a 500-person station (~200-280 t/day fluctuating)
            water = self.goods["water"]
            buffer = int(water.used_per_day * 8.5)
            export_order = int(215 * s * demand_mult)
            if water.stock > buffer:
                qty = min(export_order, water.stock - buffer)
                sold = self._consume_good("water", qty)
                if sold > 0:
                    belt_price = max(16, int(round(water.base_price * (0.85 + 0.20 * self.belt_demand))))
                    gross = sold * belt_price
                    self._transfer(OFF_STATION, ref.id, gross, "water-export")
                    levy_pct = 0.24 if self.emergency_levy else 0.14
                    self._transfer(ref.id, "ceres-council", int(gross * levy_pct), "water-levy")

        # 4. Food production (Algae & Vat Cooperative — ~85% of demand; imports top up rest)
        vats = self.employers["ceres-vats"]
        if vats.status != "failed":
            throttle = self._throttle_factor("food", 15.0) if self.goods["food"].price <= self.goods["food"].base_price else 1.0
            st = self._effective_staff("ceres-vats") * max(0.35, throttle)
            water_need = max(1, int(st * 1.9))
            pwr_need = max(1, int(st * 1.4))
            parts_need = max(1, int(round(st * 0.10)))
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
            self._produce_good("food", int(st * 17.5 * ratio))

        counter = self.employers["wanjiru-counter"]
        if counter.status != "failed":
            st = self._effective_staff("wanjiru-counter")
            pwr_got = self._consume_good("power", max(1, int(st * 0.55)))
            if pwr_got > 0:
                self._transfer(counter.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")

        # Service sectors scaled realistically to 500 residents & Belt demand
        port = self.employers["port-office"]
        if port.status != "failed":
            st = self._effective_staff("port-office")
            self._transfer(OFF_STATION, port.id, int(st * 58 * demand_mult), "berth-fee")

        hiring = self.employers["hiring-hall"]
        if hiring.status != "failed":
            st = self._effective_staff("hiring-hall")
            fee_rev = int(st * 46 * demand_mult)
            self._transfer("occator-refinery", hiring.id, int(fee_rev * 0.50), "freight-handling")
            self._transfer(OFF_STATION, hiring.id, int(fee_rev * 0.50), "cargo-handling")

        claims = self.employers["claims-exchange"]
        if claims.status != "failed":
            st = self._effective_staff("claims-exchange")
            self._transfer(OFF_STATION, claims.id, int(st * 68 * demand_mult), "claim-filing")

        clinic = self.employers["clinic-spinning-ward"]
        if clinic.status != "failed":
            st = self._effective_staff("clinic-spinning-ward")
            pwr_got = self._consume_good("power", max(1, int(st * 0.85)))
            sp_got = self._consume_good("parts", max(1, int(round(st * 0.08))))
            if pwr_got > 0:
                self._transfer(clinic.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
            if sp_got > 0:
                self._transfer(clinic.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
            self._transfer(OFF_STATION, clinic.id, int(st * 62 * self.belt_demand), "centrifuge-clinic")

        bots = self.employers["emeka-bots"]
        if bots.status != "failed":
            st = self._effective_staff("emeka-bots")
            sp_got = self._consume_good("parts", max(1, int(round(st * 0.16))))
            if sp_got > 0:
                self._transfer(bots.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
            rent_rev = int(st * 62)
            self._transfer("occator-refinery", bots.id, rent_rev // 2, "bot-rental")
            self._transfer("hiring-hall", bots.id, rent_rev - rent_rev // 2, "bot-rental")

        couriers = self.employers["amara-couriers"]
        if couriers.status != "failed":
            for client_id in ("port-office", "claims-exchange", "repair-yard", "occator-refinery", "ring-housing"):
                cl = self.employers[client_id]
                if cl.status != "failed" and cl.revenue_today > 200:
                    self._transfer(client_id, couriers.id, max(1, int(cl.revenue_today * 0.035)), "courier-fee")

        for hid, res_count in (("deck-housing", deck_res), ("ring-housing", ring_res)):
            h = self.employers[hid]
            if h.status != "failed":
                pwr_need = max(1, res_count // 6)
                parts_need = max(1, res_count // 32) if hid == "ring-housing" else max(1, res_count // 40)
                pwr_got = self._consume_good("power", pwr_need)
                sp_got = self._consume_good("parts", parts_need)
                if pwr_got > 0:
                    self._transfer(h.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
                if sp_got > 0:
                    self._transfer(h.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")

        # Dynamic resident-founded ventures earn real local/off-station revenue
        for e in self.employers.values():
            if e.founded_day == 0 or e.status == "failed":
                continue
            st = self._effective_staff(e.id)
            if st <= 0:
                continue
            if e.kind == "food":
                rev = int(st * 48)
                self._transfer("ceres-vats", e.id, rev // 3, "venture-service")
                self._transfer("hiring-hall", e.id, rev - rev // 3, "venture-service")
            elif e.kind == "yard":
                sp_got = self._consume_good("parts", max(1, int(round(st * 0.2))))
                if sp_got > 0:
                    self._transfer(e.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
                self._transfer(OFF_STATION, e.id, int(st * 60 * demand_mult), "ship-repair")
            elif e.kind == "salvage":
                self._transfer(OFF_STATION, e.id, int(st * 58 * demand_mult), "salvage")
            elif e.kind in ("bots", "courier", "hiring"):
                self._transfer("occator-refinery", e.id, int(st * 46), "contract-service")
            elif e.kind in ("claims", "clinic"):
                self._transfer(OFF_STATION, e.id, int(st * 60 * self.belt_demand), "claim-filing" if e.kind == "claims" else "centrifuge-clinic")

    def _run_council_and_air(self) -> None:
        council = self.employers["ceres-council"]
        air = self.employers["ishaan-air-plant"]
        reg = self.employers["civic-registry"]
        own_reserve = int(council.staff * council.wage * 2.5)

        # Emergency council recapitalization if public Air Plant or Registry failed while council has tax funds
        if air.status == "failed":
            restart_cost = max(int(12000 * self.scale), air.target_staff * air.wage * 8)
            if council.cash >= restart_cost + own_reserve:
                self._transfer(council.id, air.id, restart_cost, "council-budget")
                air.status = "open"
                air.loss_days = 0
                air.hours_cut = False
                air.wage = max(air.wage, 56)
                air.equipment_health = max(65, air.equipment_health)
                self._emit(
                    "air", air.place, [], [council.id, air.id],
                    f"Ceres Council reopened Air Plant & Scrubbers with {restart_cost:,} scrip in emergency funds.",
                )
        if reg.status == "failed":
            restart_cost = max(int(6000 * self.scale), reg.target_staff * reg.wage * 6)
            if council.cash >= restart_cost + own_reserve + (0 if air.status != "failed" else int(12000 * self.scale)):
                self._transfer(council.id, reg.id, restart_cost, "council-budget")
                reg.status = "open"
                reg.loss_days = 0
                reg.hours_cut = False
                self._emit(
                    "business", reg.place, [], [council.id, reg.id],
                    f"Ceres Council reopened Civic Registry with {restart_cost:,} scrip.",
                )

        # Council Emergency Air Levy response (also fires early when air plant runs short of cash!)
        if (self.air_health < 88.0 or (air.status != "failed" and air.cash < air.staff * air.wage * 4)) and not self.emergency_levy:
            self.emergency_levy = True
            self.emergency_levy_days = 0
            self._emit(
                "air", "outer-rings-terrace", [], [council.id, air.id],
                f"Ceres Council passed an emergency Air Right levy (air health {self.air_health:.0f}%).",
            )
        elif self.emergency_levy:
            self.emergency_levy_days += 1
            if self.air_health >= 95.0 and air.cash >= air.staff * air.wage * 12 and self.emergency_levy_days >= 20:
                self.emergency_levy = False
                self._emit(
                    "air", "outer-rings-terrace", [], [council.id],
                    "Ceres Council lifted the emergency Air Right levy after scrubbers stabilized.",
                )

        dock_pct = 0.12 if self.emergency_levy else 0.06
        prop_pct = 0.30 if self.emergency_levy else 0.22

        for eid in ("repair-yard", "port-office", "claims-exchange"):
            e = self.employers[eid]
            if e.status != "failed" and e.revenue_today > 0:
                self._transfer(eid, council.id, max(1, int(e.revenue_today * dock_pct)), "dock-dues")
        for hid in ("deck-housing", "ring-housing"):
            h = self.employers[hid]
            if h.status != "failed" and h.revenue_today > 0:
                self._transfer(h.id, council.id, max(1, int(h.revenue_today * prop_pct)), "property-tax")

        # Emergency council bond if air is dropping and council cash is low
        if (self.air_health < 86.0 or council.cash < council.staff * council.wage * 3) and council.cash < int(16000 * self.scale):
            credit = self.employers["ceres-credit"]
            if credit.status != "failed" and not any(ln.borrower_id == council.id for ln in self.loans):
                total_dep = sum(p.deposit for p in self.people.values())
                lendable = credit.cash - int(total_dep * 0.15)
                bond = min(lendable, int(20000 * self.scale))
                if bond >= 4000 and self._issue_loan(council.id, True, bond, 180):
                    self._emit(
                        "loan", "outer-rings-terrace", [], [council.id, credit.id],
                        f"Ceres Council issued a {bond:,}-scrip emergency bond to keep air scrubbers funded.",
                    )

        parts_need = max(1, int(2.6 * self.scale))
        pwr_need = max(1, int(12 * self.scale))
        air_need = (
            int(air.target_staff * air.wage * 1.12)
            + parts_need * self.goods["parts"].price
            + pwr_need * self.goods["power"].price
            if air.status != "failed" else 0
        )
        reg_need = int(reg.target_staff * reg.wage * 1.06) if reg.status != "failed" else 0
        # Check own_reserve AFTER emergency levy is determined
        own_reserve = int(council.staff * council.wage * 2.5)
        distributable = max(0, council.cash - own_reserve)
        total_need = air_need + reg_need
        if total_need > 0 and distributable > 0:
            # During an air emergency, prioritize Air Plant over civic paperwork
            if self.air_health < 86.0 and air_need > 0:
                air_alloc = min(distributable, air_need)
                self._transfer(council.id, air.id, air_alloc, "council-budget")
                rem = distributable - air_alloc
                if reg_need > 0 and rem > 0:
                    self._transfer(council.id, reg.id, min(rem, reg_need), "council-budget")
            else:
                scale_alloc = min(1.0, distributable / total_need)
                if air_need > 0:
                    self._transfer(council.id, air.id, int(air_need * scale_alloc), "council-budget")
                if reg_need > 0:
                    self._transfer(council.id, reg.id, int(reg_need * scale_alloc), "council-budget")

        if air.status != "failed":
            # Urgent hiring wage response when air degrades and plant is understaffed
            if self.air_health < 88.0 and air.staff < air.target_staff and self.day % 7 == 0:
                top_mkt = max(e.wage for e in self.employers.values() if e.status != "failed")
                if air.wage < top_mkt + 4 and air.cash >= air.staff * air.wage * 4:
                    new_wage = min(top_mkt + 4, air.wage + max(4, air.wage // 8))
                    if new_wage > air.wage:
                        air.wage = new_wage
                        self._emit(
                            "wage", air.place, [], [air.id],
                            f"Air Plant & Scrubbers raised daily pay to {air.wage} scrip under emergency air funding.",
                        )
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
            if eff >= 0.80:
                self.air_health = min(100.0, self.air_health + 1.4)
            elif eff >= 0.58:
                self.air_health = max(0.0, self.air_health - 0.5)
            else:
                self.air_health = max(0.0, self.air_health - 2.4)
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
        air_penalty = (82.0 - self.air_health) * 0.0009 if self.air_health < 82 else 0.0
        owned_open = {e.owner_id for e in self.employers.values() if e.owner_id and e.status != "failed"} if (self.day % 7 == 0) else set()

        for p in self.people.values():
            p.fed_today = 0

            if p.sick_days > 0:
                p.sick_days -= 1
                if self.employers["clinic-spinning-ward"].status != "failed":
                    paid = self._transfer(p.id, "clinic-spinning-ward", 25, "clinic-fee")
                    p.health = min(100, p.health + (12 if paid > 0 else 5))
                else:
                    p.health = min(100, p.health + 4)
                if p.sick_days == 0:
                    self._note_choice(p, "Recovered from illness and returned to work.")
            elif p.doing != "away":
                risk = 0.0018 + air_penalty
                if p.missed_meals >= 2:
                    risk += 0.015
                if p.home == "old-company-decks-1":
                    risk += 0.0006
                if self.rng.random() < risk:
                    p.sick_days = self.rng.randint(2, 4)
                    p.health = max(20, p.health - 22)
                    self.illness_month += 1
                    self._note_choice(p, f"Fell ill (air {self.air_health:.0f}%) and took {p.sick_days} days off.")

            if p.training_days_left > 0:
                p.training_days_left -= 1
                if p.training_days_left == 0 and p.training_skill:
                    sid = p.training_skill
                    p.skills[sid] = min(1000, p.skills.get(sid, 0) + 180)
                    p.training_skill = None
                    sname = self.content.skills[sid].name if sid in self.content.skills else sid
                    self._note_choice(p, f"Finished apprenticeship in {sname}, opening higher-paid trade work.")
                    self._emit("skill", p.place, [p.id], [], f"{p.name} completed training in {sname}.")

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
                self._pursue_ambition(p, owned_open)
                self._check_ties_and_goals(p)

            if p.bot_payments_left > 0 and self.day % 7 == 0 and p.money >= 90:
                if self._transfer(p.id, "emeka-bots", 90, "bot-installment") == 90:
                    p.bot_payments_left -= 1
                    if p.bot_payments_left == 0:
                        p.owns_bot = True
                        p.ambition = "move-up-ring"
                        self._note_choice(p, "Made final bot installment, now owns a shift bot; turning focus to better housing.")
                        self._emit("ambition", p.place, [p.id], ["emeka-bots"], f"{p.name} finished paying off a personal shift bot.")

            if self.day % 7 == 3 and p.money > 900:
                cushion = 650 if p.home != "outer-rings-terrace" else 1800
                if p.money > cushion + 200:
                    dep_amt = (p.money - cushion) // 3
                    moved = self._transfer(p.id, "ceres-credit", dep_amt, "deposit")
                    p.deposit += moved

    def _check_ties_and_goals(self, p: Person) -> None:
        total_sav = p.money + p.deposit
        if total_sav > p.goal_peak_savings:
            p.goal_peak_savings = total_sav
            p.goal_missed_logged = False
        elif p.goal_peak_savings >= 350 and not p.goal_missed_logged and total_sav < int(p.goal_peak_savings * 0.62):
            p.goal_missed_logged = True
            self._note_choice(
                p,
                f"Fell short of {p.ambition} savings goal (dropped from {p.goal_peak_savings:,} to {total_sav:,} scrip).",
            )

        # Help broke family/ties OR fall out when refusing repeated strain
        for tie in p.ties:
            tid = str(tie[0])
            other = self.people.get(tid)
            if other is None or other.doing == "away":
                continue
            if other.money < 45 and other.rent_arrears >= 1:
                kind = str(tie[1])
                is_family = kind in ("mother", "son", "daughter-of-original", "copy-of-mother", "partner", "crewmate", "former-crew")
                trust = int(tie[2])
                if p.money >= (340 if is_family else 520) and trust >= 0:
                    gift = min(140, (p.money - 200) // 3)
                    if gift >= 60:
                        sent = self._transfer(p.id, other.id, gift, "family-help")
                        if sent > 0:
                            tie[2] = min(100, trust + 10)
                            self._note_choice(p, f"Sent {sent} scrip to help {other.name} ({kind}) cover rent and food.")
                            self._note_choice(other, f"Accepted {sent} scrip from {p.name} to stay housed.")
                            break
                elif is_family and p.money < 140 and trust > -40 and self.rng.random() < 0.25:
                    tie[2] = trust - 20
                    self._note_choice(p, f"Fell out with {other.name} after turning down a plea for scrip.")
                    break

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

    def _pursue_ambition(self, p: Person, owned_open: set[str] | None = None) -> None:
        if p.ambition == "move-up-ring" and p.employer and p.home in HOUSING_LADDER:
            idx = HOUSING_LADDER.index(p.home)
            if idx < len(HOUSING_LADDER) - 1:
                next_home = HOUSING_LADDER[idx + 1]
                next_rent = RENT_BY_PLACE[next_home]
                if p.wage >= next_rent + 14 and (p.money + p.deposit) >= next_rent * 50:
                    p.home = next_home
                    p.routine.home_place = next_home
                    self._note_choice(p, f"Upgraded housing to {self.places[next_home].name} with steady wages and savings.")
                    self._emit("housing", next_home, [p.id], [], f"{p.name} moved up to {self.places[next_home].name}.")
                    return

        owners = owned_open if owned_open is not None else {e.owner_id for e in self.employers.values() if e.owner_id and e.status != "failed"}
        wants_trade = (
            p.id not in owners
            and (p.ambition == "learn-trade" or (p.employer and p.wage < 44 and (p.money + p.deposit) >= 500))
        )
        if wants_trade and p.training_days_left == 0 and p.sick_days == 0:
            best_sid = None
            best_fee = 10**9
            for sid, sdef in self.content.skills.items():
                cur_lvl = p.skills.get(sid, 0)
                if cur_lvl < 320 and sdef.apprentice_fee < best_fee:
                    if p.money >= sdef.apprentice_fee + 260:
                        best_sid = sid
                        best_fee = sdef.apprentice_fee
            if best_sid:
                master_emp = SKILL_EMPLOYER.get(best_sid, "hiring-hall")
                if self._transfer(p.id, master_emp, best_fee, "training-fee") == best_fee:
                    p.training_skill = best_sid
                    p.training_days_left = 7
                    sname = self.content.skills[best_sid].name
                    self._note_choice(p, f"Paid {best_fee} scrip to change trade and apprentice in {sname}.")
                    return

        if p.ambition == "buy-bot" and not p.owns_bot and p.bot_payments_left == 0:
            if p.money >= 500 and self.employers["emeka-bots"].status != "failed":
                p.bot_payments_left = 10
                self._note_choice(p, "Signed a 10-week installment contract for a personal shift bot.")

    # ------------------------------------------------------------------
    # Dynamic Businesses: Births & Buyouts
    # ------------------------------------------------------------------
    def _run_business_dynamics(self) -> None:
        # 1. Buyouts: wealthy profitable firm saves a genuinely failed or deeply insolvent enterprise
        for target in list(self.employers.values()):
            if target.kind in ("council", "registry", "air", "credit"):
                continue
            if target.status == "open":
                continue
            if target.status == "strained" and target.loss_days < 8:
                continue
            if (self.day - target.last_layoff_day) < 10 and target.status != "failed":
                continue
            payroll = max(1, target.staff * target.wage) if target.staff > 0 else target.wage * 2
            buyout_price = max(1200, int(payroll * 3.5))
            working_cap = max(2400, int(payroll * 8))
            buyer_emp = None
            for cand in self.employers.values():
                if cand.id == target.id or cand.status != "open":
                    continue
                if cand.cash > (buyout_price + working_cap) * 3:
                    buyer_emp = cand
                    break
            if buyer_emp is not None:
                if target.owner_id and target.owner_id in self.people:
                    self._transfer(buyer_emp.id, target.owner_id, buyout_price, "buyout-price")
                self._transfer(buyer_emp.id, target.id, working_cap, "buyout-capital")
                target.status = "open"
                target.loss_days = 0
                target.hours_cut = False
                target.equipment_health = max(72, target.equipment_health)
                target.owner_id = buyer_emp.owner_id
                target.last_layoff_day = self.day  # brief recovery cooldown
                self.buyouts_total += 1
                self._emit(
                    "business", target.place, [], [buyer_emp.id, target.id],
                    f"{buyer_emp.name} bought out {target.name} and injected {working_cap:,} scrip in operating cash.",
                )
                break

        # 2. New business births by skilled residents with savings
        open_ventures = sum(1 for e in self.employers.values() if e.founded_day > 0 and e.status != "failed")
        if open_ventures >= 10:
            return
        owned_open = {e.owner_id for e in self.employers.values() if e.owner_id and e.status != "failed"}
        for p in self.people.values():
            if p.doing == "away" or p.id in owned_open or p.sick_days > 0:
                continue
            wealth = p.money + p.deposit
            if wealth < 2600:
                continue
            best_skill = None
            best_lvl = 0
            for sid, lvl in p.skills.items():
                if sid in SKILL_TO_VENTURE and lvl >= 380 and lvl > best_lvl:
                    best_skill = sid
                    best_lvl = lvl
            if best_skill is None or self.rng.random() > 0.25:
                continue
            kind, suffix, place, base_wage, inc_meal = SKILL_TO_VENTURE[best_skill]
            startup_cap = 2000
            if p.money < startup_cap:
                pull = min(p.deposit, startup_cap - p.money)
                if pull > 0 and self.employers["ceres-credit"].cash >= pull:
                    self._transfer("ceres-credit", p.id, pull, "deposit-withdrawal")
                    p.deposit -= pull
            if p.money < startup_cap:
                continue
            vid = f"venture-{self.next_venture_id}"
            self.next_venture_id += 1
            surname = p.name.split()[-1]
            vname = f"{surname} {suffix}"
            if p.employer:
                old_e = self.employers[p.employer]
                old_e.staff = max(0, old_e.staff - 1)
            new_emp = Employer(
                id=vid, name=vname, place=place, kind=kind, skill_id=best_skill,
                owner_id=p.id, cash=0, wage=base_wage, base_wage=base_wage,
                target_staff=max(2, int(round(4 * self.scale))), min_staff=1,
                staff=1, status="open", includes_meal=inc_meal,
                equipment_health=95, founded_day=self.day,
            )
            self.employers[vid] = new_emp
            self._transfer(p.id, vid, startup_cap, "business-investment")
            p.employer = vid
            p.wage = base_wage
            p.job_title = f"Owner, {vname}"
            p.seeking = False
            p.routine.work_place = place
            self.ventures_founded_total += 1
            self._note_choice(p, f"Invested {startup_cap:,} scrip of savings to open {vname}.")
            self._emit("business", place, [p.id], [vid], f"{p.name} opened {vname} with {startup_cap:,} scrip in startup capital.")
            break

    # ------------------------------------------------------------------
    # Capital Reinvestment, Bonuses, Draws, Dividends & Remittances
    # ------------------------------------------------------------------
    def _run_capital_reinvestment(self) -> None:
        """Healthy firms buy off-station machinery/spares to upgrade productivity & condition."""
        for e in self.employers.values():
            if e.status == "failed" or e.kind in ("council", "registry", "credit"):
                continue
            reserve = max(int(12000 * self.scale), e.staff * e.wage * 32)
            if e.cash > reserve + 4000:
                budget = min(int(18000 * self.scale), (e.cash - reserve) // 4)
                spent = self._transfer(e.id, OFF_STATION, budget, "import-equipment")
                if spent > 0:
                    e.equipment_health = min(100, e.equipment_health + 16)
                    e.productivity_bonus = min(1.35, e.productivity_bonus + 0.015)

    def _pay_profit_bonuses(self) -> None:
        """Flush firms share surplus with staff so earnings flow back into households & prices."""
        for e in self.employers.values():
            if e.status != "open" or e.staff <= 0 or e.kind in ("council", "registry", "air"):
                continue
            reserve = max(int(16000 * self.scale), e.staff * e.wage * 42)
            if e.cash > reserve + e.staff * 100:
                pool = min((e.cash - reserve) // 6, e.staff * 220)
                per_worker = pool // e.staff
                if per_worker >= 40:
                    for p in self.people.values():
                        if p.employer == e.id and p.doing != "away":
                            self._transfer(e.id, p.id, per_worker, "profit-bonus")

    def _pay_owner_draws(self) -> None:
        for e in self.employers.values():
            if e.status == "failed" or not e.owner_id:
                continue
            if e.kind in ("council", "registry", "air"):
                continue
            owner = self.people.get(e.owner_id)
            if not owner:
                continue
            reserve = max(int(10000 * self.scale), e.staff * e.wage * 30)
            if e.cash > reserve + 1200:
                draw = min(1500, (e.cash - reserve) // 16)
                if draw > 0:
                    paid = self._transfer(e.id, owner.id, draw, "owner-draw")
                    if paid > 0:
                        self._note_choice(owner, f"Drew {paid} scrip in owner profit from {e.name}.", tag="owner-draw")

    def _pay_earth_dividends(self) -> None:
        for e in self.employers.values():
            if e.earth_owned_pct <= 0 or e.status == "failed":
                continue
            reserve = max(int(8000 * self.scale), e.staff * e.wage * 26)
            if e.cash > reserve:
                div = ((e.cash - reserve) * e.earth_owned_pct) // 100
                if div > 0:
                    self._transfer(e.id, OFF_STATION, div, "earth-dividend")

    def _pay_remittances(self) -> None:
        """Wealthy residents remit a modest share to off-station family or longevity savings."""
        for p in self.people.values():
            if p.money >= 2400:
                rem = (p.money - 1600) // 12
                if rem >= 50:
                    self._transfer(p.id, OFF_STATION, rem, "remittance")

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
        if total_deposits <= 0 or credit.cash < int(total_deposits * 0.35):
            return
        pool = min(credit.cash // 18, int(total_deposits * 0.015))
        if pool <= 0:
            return
        for p in self.people.values():
            if p.deposit > 0:
                share = (pool * p.deposit) // total_deposits
                if share > 0:
                    self._transfer(credit.id, p.id, share, "deposit-interest")

    # ------------------------------------------------------------------
    # Imports (with real orbital transit times and delay risk)
    # ------------------------------------------------------------------
    def _run_imports(self) -> None:
        # Align import band [0.85, 1.08] * target_days with price discovery band so imports don't create permanent gluts
        parts = self.goods["parts"]
        trigger_parts = max(int(120 * self.scale), int(parts.used_per_day * parts.target_days * 0.85))
        cap_parts = max(int(180 * self.scale), int(parts.used_per_day * parts.target_days * 1.08))
        if parts.pending_import_qty == 0 and parts.stock < trigger_parts:
            importer = self.employers["repair-yard"] if self.employers["repair-yard"].cash >= parts.import_price * 20 else self.employers["occator-refinery"]
            need = min(cap_parts - parts.stock, int(220 * self.scale))
            qty = min(need, importer.cash // max(1, parts.import_price))
            if qty > 0:
                self._transfer(importer.id, OFF_STATION, qty * parts.import_price, "import-parts")
                parts.pending_import_qty = qty
                parts.pending_import_day = self.day + self.rng.randint(3, 6)

        food = self.goods["food"]
        trigger_food = max(int(900 * self.scale), int(food.used_per_day * food.target_days * 0.85))
        cap_food = max(int(1200 * self.scale), int(food.used_per_day * food.target_days * 1.08))
        if food.pending_import_qty == 0 and food.stock < trigger_food:
            importer = self.employers["ceres-vats"] if self.employers["ceres-vats"].status != "failed" else self.employers["port-office"]
            need = min(cap_food - food.stock, int(2000 * self.scale))
            qty = min(need, importer.cash // max(1, food.import_price))
            if qty > 0:
                self._transfer(importer.id, OFF_STATION, qty * food.import_price, "import-food")
                food.pending_import_qty = qty
                food.pending_import_day = self.day + self.rng.randint(3, 6)

    # ------------------------------------------------------------------
    # Labor Market (with hiring-freeze & layoff cooldown to stop churn!)
    # ------------------------------------------------------------------
    def _run_labor_market(self) -> None:
        for e in self.employers.values():
            if e.status == "failed":
                continue
            est_payroll = max(1, e.staff * e.wage)
            runway_days = e.cash / est_payroll if e.staff > 0 else 999.0
            if e.cash < est_payroll:
                e.loss_days += 1
                e.hours_cut = True
                e.status = "strained"
                if e.staff > e.min_staff and e.loss_days >= 3:
                    self._lay_off_one(e)
                elif e.loss_days >= 12 and e.kind not in ("council",):
                    self._fail_employer(e)
                    continue
            else:
                e.loss_days = max(0, e.loss_days - 1)
                e.hours_cut = runway_days < 8.0
                e.status = "strained" if runway_days < 8.0 else "open"

            # Dynamic target staffing: expand when booming, contract slightly when demand slumps
            if self.day % 30 == 15:
                if runway_days > 45 and e.staff >= e.target_staff and e.kind in ("refinery", "yard", "vats", "food", "clinic", "port", "hiring"):
                    e.target_staff += 1
                elif runway_days < 12 and e.target_staff > e.min_staff:
                    e.target_staff -= 1

            openings = max(0, e.target_staff - e.staff)
            if openings > 0 and runway_days > 24:
                e.unfilled_days += 1
                if e.unfilled_days >= 10:
                    e.wage += max(2, e.wage // 20)
                    e.unfilled_days = 0
                    self._emit(
                        "wage", e.place, [], [e.id],
                        f"{e.name} raised daily pay to {e.wage} scrip to fill {openings} open slots.",
                    )
            else:
                e.unfilled_days = 0
                if runway_days < 14 and e.wage > int(e.base_wage * 0.75) and self.day % 14 == 0:
                    e.wage = max(int(e.base_wage * 0.75), e.wage - max(2, e.wage // 25))

        if self.day % 7 == 2:
            churn_count = 0
            for p in self.people.values():
                if churn_count >= max(2, int(3 * self.scale)):
                    break
                if p.written or not p.employer or p.doing == "away" or p.sick_days > 0:
                    continue
                if self.rng.random() < 0.008 and (p.money + p.deposit) >= 220:
                    old_e = self.employers[p.employer]
                    if old_e.staff > old_e.min_staff and old_e.owner_id != p.id:
                        old_e.staff -= 1
                        p.employer = None
                        p.wage = 0
                        p.job_title = None
                        p.seeking = True
                        p.routine.work_place = None
                        self._note_choice(p, f"Left {old_e.name} to look for better terms.")
                        churn_count += 1

        # Strictly block hiring during cash strain or layoff cooldown (prevents hire-fire ping-pong!)
        open_emps = [
            e for e in self.employers.values()
            if e.status == "open"
            and not e.hours_cut
            and e.staff < e.target_staff
            and e.cash > max(e.wage * 14, e.staff * e.wage * 10)
            and (self.day - e.last_layoff_day) >= 14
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
                    if cur_e.owner_id == p.id:
                        continue
                    best = None
                    for e in open_emps:
                        if e.id == cur_e.id or e.staff >= e.target_staff:
                            continue
                        if e.id == p.last_layoff_emp and (self.day - p.last_layoff_day) < 21:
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

            for p in self.people.values():
                if not p.seeking or p.doing == "away" or p.sick_days > 0 or p.training_days_left > 0:
                    continue
                chosen = None
                for e in open_emps:
                    if e.staff >= e.target_staff:
                        continue
                    if e.id == p.last_layoff_emp and (self.day - p.last_layoff_day) < 21:
                        continue
                    if p.skills.get(e.skill_id, 0) >= 200 or e.wage <= 50:
                        chosen = e
                        break
                if chosen is None:
                    avail = [
                        e for e in open_emps
                        if e.staff < e.target_staff and not (e.id == p.last_layoff_emp and (self.day - p.last_layoff_day) < 21)
                    ]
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
            if p.employer == e.id and not p.written and e.owner_id != p.id:
                victim = p
                break
        if victim is None:
            return
        victim.employer = None
        victim.wage = 0
        victim.job_title = None
        victim.seeking = True
        victim.routine.work_place = None
        victim.last_layoff_emp = e.id
        victim.last_layoff_day = self.day
        e.staff = max(0, e.staff - 1)
        e.last_layoff_day = self.day
        self.layoffs_month += 1
        self.layoffs_total += 1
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
    # Dynamic Prices (smooth proportional band with deadband for power)
    # ------------------------------------------------------------------
    def _update_prices(self) -> None:
        # Adjust prices on a measured cadence with damped steps (prevents 1.06^N runaway while shipments transit)
        if self.day % 2 != 0:
            for g in self.goods.values():
                g.made_per_day = (g.made_per_day * 6 + g.made_today) // 7
                g.used_per_day = (g.used_per_day * 6 + g.used_today) // 7
            return

        for g in self.goods.values():
            g.made_per_day = (g.made_per_day * 6 + g.made_today) // 7
            g.used_per_day = (g.used_per_day * 6 + g.used_today) // 7

            target_stock = max(1, g.used_per_day * g.target_days)
            ratio = g.stock / target_stock

            delta = 0
            if g.id == "power":
                if ratio < 0.72:
                    delta = max(1, round(g.base_price * 0.12))
                elif ratio < 0.88:
                    delta = 1
                elif ratio > 1.32:
                    delta = -max(1, round(g.base_price * 0.10))
                elif ratio > 1.15:
                    delta = -1
            else:
                step_up = max(1, round(g.base_price * 0.08))
                step_dn = max(1, round(g.base_price * 0.06))
                if ratio < 0.45:
                    delta = step_up * 2
                elif ratio < 0.82:
                    delta = step_up
                elif ratio > 1.75:
                    delta = -step_dn * 2
                elif ratio > 1.28:
                    delta = -step_dn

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
        open_emps = sum(1 for e in self.employers.values() if e.status != "failed")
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
            "belt_demand": round(self.belt_demand, 2),
            "employers_open": open_emps,
            "employers_total": len(self.employers),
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
            "belt_demand": self.belt_demand,
            "emergency_levy": self.emergency_levy,
            "emergency_levy_days": self.emergency_levy_days,
            "next_venture_id": self.next_venture_id,
            "ventures_founded_total": self.ventures_founded_total,
            "buyouts_total": self.buyouts_total,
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
            "layoffs_total": self.layoffs_total,
            "illness_month": self.illness_month,
            "monthly_history": self.monthly_history,
            "tracked_ids": self.tracked_ids,
            "tracked_logs": self.tracked_logs,
            "tracked_owner_draws": self.tracked_owner_draws,
            "goods": {
                gid: [g.id, g.name, g.unit, g.stock, g.price, g.base_price, g.target_days,
                      g.import_price, g.made_today, g.used_today, g.made_per_day,
                      g.used_per_day, g.shortage_days, g.shortage_today,
                      g.pending_import_qty, g.pending_import_day]
                for gid, g in self.goods.items()
            },
            "employers": {
                eid: [e.id, e.name, e.place, e.kind, e.skill_id, e.owner_id, e.cash, e.wage,
                      e.base_wage, e.target_staff, e.min_staff, e.staff, e.status,
                      e.unfilled_days, e.loss_days, e.revenue_today, e.payroll_today,
                      e.hours_cut, e.includes_meal, e.earth_owned_pct,
                      e.equipment_health, e.productivity_bonus, e.last_layoff_day, e.founded_day]
                for eid, e in self.employers.items()
            },
            "ships": {
                sid: [s.id, s.name, s.kind, s.berth, s.yard, s.route, s.state, s.cycle_days,
                      s.voyage_days, s.dock_stay_days, s.next_depart_min, s.state_until_min,
                      s.last_depart_min, s.arrive_min, s.crew_ids, s.hired_hand_ids,
                      s.open_berth_pay, s.open_berth_role, s.open_berth_days,
                      s.cargo_water, s.voyages_done, s.delayed_days]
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
                 p.rent_arrears, p.credit_score, p.last_layoff_emp, p.last_layoff_day,
                 p.goal_peak_savings, p.goal_missed_logged, p.choices]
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
        sim.belt_demand = float(data["belt_demand"])
        sim.emergency_levy = bool(data["emergency_levy"])
        sim.emergency_levy_days = int(data["emergency_levy_days"])
        sim.next_venture_id = int(data["next_venture_id"])
        sim.ventures_founded_total = int(data["ventures_founded_total"])
        sim.buyouts_total = int(data["buyouts_total"])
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
        sim.layoffs_total = data["layoffs_total"]
        sim.illness_month = data["illness_month"]
        sim.monthly_history = list(data["monthly_history"])
        sim.tracked_ids = list(data["tracked_ids"])
        sim.tracked_logs = {k: list(v) for k, v in data["tracked_logs"].items()}
        sim.tracked_owner_draws = {k: int(v) for k, v in data["tracked_owner_draws"].items()}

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
                last_layoff_emp=row[32], last_layoff_day=row[33],
                goal_peak_savings=row[34], goal_missed_logged=row[35],
                choices=[list(c) for c in row[36]],
            )
            sim.people[p.id] = p
            sim._people_order.append(p.id)
        return sim
