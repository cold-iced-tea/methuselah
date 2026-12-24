"""Core deterministic simulation engine for the Ceres living station (2180).

Scale architecture (docs/history.md):
- ~1.5 million residents carried as exact whole-number cohorts (ring, trade,
  age band, means band, shareholder) alongside full individual lives (default
  5,000, always including the 29 written residents) in the exact same economy.
- 60,000 numbered founding share certificates (1..60,000) tracked via exact
  run-length ranges in `ShareRegistry`: 1 vote + 1/60,000 of water money,
  passing whole to 1 heir, monthly duty clause, proxy signing for advances,
  rare sale from ruin.
- Explicit ownership on every firm (person, families, company, council).
  USNA (American) companies hold ~30% of Ceres's finance at start.
- 2151-2181 Water Agreement: ordinary contract giving named American buyer
  first call on a yearly water quota at a fixed price below market until
  14 August 2181 (day 365).
"""

from __future__ import annotations

import json
import math
import random
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .content import ContentBundle, load_content
from .groups import (
    DEFAULT_INDIVIDUALS,
    RING_HOME_PLACE,
    TOTAL_POPULATION_DEFAULT,
    TRADE_TO_EMPLOYER,
    TRADE_TO_SKILL,
    Cohort,
    age_for_band,
    build_cohorts,
)
from .models import Employer, Good, Loan, Person, Place, Routine, Ship
from .names import generate_age, generate_ambition, generate_name
from .shares import TOTAL_SHARES, ShareRegistry, WaterContract

OFF_STATION = "off-station"
DEFAULT_START = "2180-08-14T00:00:00+00:00"
CONTENT_SHIP_EPOCH = "2260-08-14T00:00:00+00:00"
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

# Explicit ownership table (percentages summing to 100) for every firm.
FIRM_OWNERS: dict[str, dict[str, int]] = {
    "occator-refinery": {"usna-finance": 30, "families": 55, "ceres-council": 15},
    "ceres-power": {"usna-finance": 30, "families": 55, "ceres-council": 15},
    "ceres-vats": {"families": 80, "ceres-council": 20},
    "wanjiru-counter": {"person:wanjiru-lindqvist": 100},
    "ishaan-air-plant": {"ceres-council": 100},
    "ceres-council": {"ceres-council": 100},
    "civic-registry": {"ceres-council": 100},
    "repair-yard": {"person:petra-solis": 35, "families": 45, "usna-finance": 20},
    "port-office": {"usna-finance": 35, "ceres-council": 45, "families": 20},
    "hiring-hall": {"person:chidi-okonkwo": 40, "families": 40, "usna-finance": 20},
    "claims-exchange": {"person:farid-mensah": 40, "usna-finance": 30, "families": 30},
    "clinic-spinning-ward": {"families": 60, "ceres-council": 25, "usna-finance": 15},
    "deck-housing": {"usna-finance": 40, "families": 60},
    "ring-housing": {"usna-finance": 25, "families": 75},
    "emeka-bots": {"person:emeka-sorensen": 50, "families": 50},
    "amara-couriers": {"person:amara-ndiaye": 50, "families": 50},
    "salvage-second-thought": {"person:sanaa-haddad": 60, "families": 40},
    "shipping-lines": {"usna-finance": 35, "families": 65},
    "ceres-credit": {"usna-finance": 20, "families": 80},
    "usna-finance": {"off-station": 100},
}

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


def _weighted_median_and_top_share(buckets: list[tuple[int, int]]) -> tuple[int, float]:
    total_pop = sum(c for _, c in buckets)
    if total_pop <= 0:
        return 0, 0.0
    buckets.sort(key=lambda pair: pair[0])
    total_wealth = sum(w * c for w, c in buckets)
    mid = total_pop // 2
    acc = 0
    med = 0
    for w, c in buckets:
        acc += c
        if acc >= mid:
            med = w
            break
    if total_wealth <= 0:
        return med, 0.0
    top_n = max(1, total_pop // 10)
    rem = top_n
    top_wealth = 0
    for w, c in reversed(buckets):
        take = c if c <= rem else rem
        top_wealth += w * take
        rem -= take
        if rem <= 0:
            break
    return int(med), round(top_wealth / total_wealth, 4)


class Simulation:
    """Deterministic Ceres living-station simulation (2180, 1.5M people, 60k shares)."""

    def __init__(self, seed: int, start_iso: str, content: ContentBundle | None = None) -> None:
        self.seed = int(seed)
        self.start_dt = _parse_iso(start_iso)
        self.content = content or load_content()
        self.rng = random.Random(self.seed)

        self.sim_minutes = 0
        self.day = 0
        self.cpu_seconds = 0.0
        self.group_cpu_seconds = 0.0
        self.indiv_cpu_seconds = 0.0
        self._adv_t0: float | None = None
        self.event_seq = 0
        self.total_events = 0
        self.events: deque[dict[str, Any]] = deque(maxlen=EVENT_HISTORY_LIMIT)

        # Accounting (exact whole scrip across individuals + cohorts + firms)
        self.initial_money = 0
        self.money_in = 0
        self.money_out = 0
        self.ledger_by_reason: dict[str, int] = {}
        self.money_in_month = 0
        self.money_out_month = 0
        self.water_export_rev_month = 0
        self.last_water_royalty_per_share = 0
        self.usna_finance_start_share = 0.0

        # Scale & macro
        self.total_population = TOTAL_POPULATION_DEFAULT
        self.scale = 1.0
        self.belt_demand = 1.0
        self.emergency_levy = False
        self.emergency_levy_days = 0
        self.renew_water_contract = False

        # Optional shock windows (start_day_inclusive, end_day_exclusive)
        self.pause_ice_exports_range: tuple[int, int] | None = None
        self.half_power_range: tuple[int, int] | None = None

        # World state
        self.places: dict[str, Place] = {}
        self.goods: dict[str, Good] = {}
        self.employers: dict[str, Employer] = {}
        self.owners: dict[str, dict[str, int]] = {k: dict(v) for k, v in FIRM_OWNERS.items()}
        self.people: dict[str, Person] = {}
        self._people_order: list[str] = []
        self.cohorts: dict[str, Cohort] = {}
        self.shares = ShareRegistry()
        self.water_contract: WaterContract | None = None
        self.promoted_count = 0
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
        self.yearly_history: list[dict[str, Any]] = []
        self.tracked_ids: list[str] = []
        self.tracked_logs: dict[str, list[str]] = {}
        self.tracked_owner_draws: dict[str, int] = {}
        self.ventures_founded_total = 0
        self.buyouts_total = 0

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------
    @classmethod
    def new(
        cls,
        seed: int,
        residents: int = DEFAULT_INDIVIDUALS,
        start: str = DEFAULT_START,
        total_population: int = TOTAL_POPULATION_DEFAULT,
        renew_water_contract: bool = False,
        pause_ice_exports_range: tuple[int, int] | None = None,
        half_power_range: tuple[int, int] | None = None,
    ) -> "Simulation":
        t0 = time.perf_counter()
        content = load_content()
        sim = cls(seed=seed, start_iso=start, content=content)
        indiv_count = max(29, int(residents))
        sim.total_population = max(indiv_count, int(total_population))
        sim.renew_water_contract = bool(renew_water_contract)
        sim.pause_ice_exports_range = pause_ice_exports_range
        sim.half_power_range = half_power_range
        sim._build_world(indiv_count)
        sim.cpu_seconds += time.perf_counter() - t0
        return sim

    def _build_world(self, indiv_count: int) -> None:
        self.scale = max(1.0, self.total_population / 500.0)
        s = self.scale

        for pdef in self.content.places.values():
            self.places[pdef.id] = Place(
                id=pdef.id, name=pdef.name, ring=pdef.ring, kind=pdef.kind,
                open_days=pdef.open_days, open_from=pdef.open_from, open_to=pdef.open_to,
                rent_per_day=RENT_BY_PLACE.get(pdef.id, 0),
            )

        self.goods = {
            "water": Good(
                id="water", name="Water & Propellant", unit="t",
                stock=int(5500 * s), price=25, base_price=25,
                target_days=10, import_price=38,
                made_per_day=int(540 * s), used_per_day=int(520 * s),
            ),
            "food": Good(
                id="food", name="Food & Vat Protein", unit="meal",
                stock=int(11500 * s), price=6, base_price=6,
                target_days=11, import_price=9,
                made_per_day=int(830 * s), used_per_day=int(980 * s),
            ),
            "parts": Good(
                id="parts", name="Parts & Spares", unit="unit",
                stock=int(620 * s), price=40, base_price=40,
                target_days=10, import_price=58,
                made_per_day=int(42 * s), used_per_day=int(48 * s),
            ),
            "power": Good(
                id="power", name="Power", unit="MWh",
                stock=int(2600 * s), price=10, base_price=10,
                target_days=4, import_price=28,
                made_per_day=int(590 * s), used_per_day=int(590 * s),
            ),
        }

        emp_specs = [
            ("occator-refinery", "Occator Ice Refinery", "tram-gate-occator", "refinery",
             "zero-g-rigging", None, int(42000 * s), 60, 0.11, 10, False, 0),
            ("ceres-power", "Ceres Solar & Fusion Grid", "air-plant-annex", "power",
             "life-support", None, int(24000 * s), 56, 0.06, 5, False, 0),
            ("ceres-vats", "Algae & Vat Cooperative", "inner-rings-commons", "vats",
             "galley-craft", None, int(26000 * s), 44, 0.095, 8, True, 0),
            ("wanjiru-counter", "Wanjiru's Counter", "wanjiru-counter", "food",
             "galley-craft", "wanjiru-lindqvist", int(14000 * s), 38, 0.045, 4, True, 0),
            ("ishaan-air-plant", "Air Plant & Scrubbers", "air-plant-annex", "air",
             "life-support", None, int(24000 * s), 54, 0.06, 6, False, 0),
            ("ceres-council", "Ceres Council & Civic Works", "outer-rings-terrace", "council",
             "civic-records", None, int(48000 * s), 56, 0.05, 3, False, 0),
            ("civic-registry", "Civic Registry", "civic-registry", "registry",
             "civic-records", None, int(14000 * s), 52, 0.02, 2, False, 0),
            ("repair-yard", "Solis Repair Yard", "repair-yard", "yard",
             "hull-and-seals", "petra-solis", int(28000 * s), 58, 0.10, 8, False, 0),
            ("port-office", "Port Office & Berths", "port-office", "port",
             "manifest-and-ledger", None, int(24000 * s), 54, 0.07, 4, False, 0),
            ("hiring-hall", "Okonkwo Hiring & Freight", "hiring-hall", "hiring",
             "cargo-handling", "chidi-okonkwo", int(20000 * s), 40, 0.12, 8, False, 0),
            ("claims-exchange", "Claims Exchange", "claims-exchange", "claims",
             "brokerage-and-escrow", "farid-mensah", int(18000 * s), 58, 0.03, 3, False, 0),
            ("clinic-spinning-ward", "Spinning Ward Clinic", "clinic-spinning-ward", "clinic",
             "spin-ward-care", None, int(20000 * s), 54, 0.05, 4, False, 0),
            ("deck-housing", "Old Company Decks", "old-company-decks-3", "housing",
             "station-stewardship", None, int(26000 * s), 36, 0.04, 3, False, 0),
            ("ring-housing", "Ring Housing Trust", "middle-rings-plaza", "housing",
             "station-stewardship", None, int(28000 * s), 44, 0.12, 3, False, 0),
            ("emeka-bots", "Deck 1 Bot Rental Bay", "old-company-decks-1", "bots",
             "bot-maintenance", "emeka-sorensen", int(14000 * s), 52, 0.025, 2, False, 0),
            ("amara-couriers", "Inter-Ring Couriers", "docks-concourse", "courier",
             "courier-craft", "amara-ndiaye", int(10000 * s), 40, 0.025, 2, False, 0),
            ("salvage-second-thought", "Second Thought Salvage", "berths-north", "salvage",
             "vacuum-operations", "sanaa-haddad", int(12000 * s), 50, 0.004, 1, False, 0),
            ("shipping-lines", "Belt Hauler Operations", "berths-north", "shipping",
             "zero-g-rigging", None, int(26000 * s), 48, 0.02, 3, False, 0),
            ("ceres-credit", "Ceres Credit Union", "middle-rings-plaza", "credit",
             "manifest-and-ledger", None, int(22000 * s), 52, 0.005, 2, False, 0),
            ("usna-finance", "USNA Belt Finance Corp", "port-office", "usna",
             "brokerage-and-escrow", None, int(10000 * s), 60, 0.002, 2, False, 0),
        ]
        for (eid, name, place, kind, skill, owner, cash, wage, share, min_st, meal, earth_pct) in emp_specs:
            target = max(min_st, int(round(self.total_population * share)))
            self.employers[eid] = Employer(
                id=eid, name=name, place=place, kind=kind, skill_id=skill,
                owner_id=owner, cash=cash, wage=wage, base_wage=wage,
                target_staff=target, min_staff=min_st, includes_meal=meal,
                earth_owned_pct=earth_pct,
                equipment_health=90 + self.rng.randint(0, 10),
            )

        # Ships mapped from content/ships epoch (2260) onto 2180-08-14
        ship_epoch_dt = _parse_iso(CONTENT_SHIP_EPOCH)
        for sdef in self.content.ships.values():
            dep_dt = _parse_iso(sdef.next_departure)
            offset_min = int((dep_dt - ship_epoch_dt).total_seconds() // 60)
            dep_min = max(60, ((offset_min + 59) // 60) * 60)
            open_pay = sdef.open_berths[0][1] if sdef.open_berths else 0
            open_role = sdef.open_berths[0][0] if sdef.open_berths else None
            open_days = sdef.open_berths[0][2] if sdef.open_berths else sdef.voyage_days
            crew_ids = [pid for _, pid in sdef.crew if pid]
            self.ships[sdef.id] = Ship(
                id=sdef.id, name=sdef.name, kind=sdef.kind, berth=sdef.berth,
                yard=sdef.yard, route=sdef.route, state="docked",
                cycle_days=sdef.cycle_days, voyage_days=sdef.voyage_days,
                dock_stay_days=sdef.dock_stay_days, next_depart_min=dep_min,
                state_until_min=dep_min, last_depart_min=dep_min - sdef.cycle_days * MINUTES_PER_DAY,
                arrive_min=None, crew_ids=crew_ids, hired_hand_ids=[],
                open_berth_pay=open_pay, open_berth_role=open_role, open_berth_days=open_days,
            )

        # 29 written residents
        skill_ids = tuple(self.content.skills.keys())
        for rdef in self.content.residents:
            emp_id = WRITTEN_JOB_EMPLOYER.get(rdef.id)
            if emp_id and emp_id not in self.employers:
                emp_id = None
            work_place = rdef.job_place or (self.employers[emp_id].place if emp_id else None)
            wf_h = _clamp(rdef.work_from // 60, 0, 22)
            wt_h = _clamp(max(wf_h + 4, rdef.work_to // 60), 1, 23)
            sf_h = _clamp(rdef.sleep_from // 60, 0, 23)
            st_h = _clamp(rdef.sleep_to // 60, 0, 23)
            skills_map = {sid: 520 + self.rng.randint(0, 180) for sid in rdef.skills}
            if emp_id and self.employers[emp_id].skill_id not in skills_map:
                skills_map[self.employers[emp_id].skill_id] = 360 + self.rng.randint(0, 120)
            wage = rdef.job_pay if rdef.job_pay > 0 else (self.employers[emp_id].wage if emp_id else 0)
            p = Person(
                id=rdef.id, name=rdef.name, age=rdef.age, written=True,
                home=rdef.home, place=rdef.home, to=None, depart_min=0, arrive_min=None,
                doing="sleep", employer=emp_id, money=rdef.money, deposit=0,
                skills=skills_map, ties=[[to, kind, trust] for to, kind, trust in rdef.relationships],
                ambition=WRITTEN_AMBITIONS.get(rdef.id, "steady-living"),
                health=90 + self.rng.randint(0, 10), fed_today=0,
                seeking=(emp_id is None), job_title=rdef.job_title, wage=wage,
                routine=Routine(
                    days_mask=0b0111111 if rdef.tier == "named" else 0b0011111,
                    work_start_hour=wf_h, work_end_hour=wt_h,
                    sleep_start_hour=sf_h, sleep_end_hour=st_h,
                    work_place=work_place, home_place=rdef.home,
                ),
                bot_payments_left=9 if rdef.id == "emeka-sorensen" else 0,
                goal_peak_savings=rdef.money,
            )
            self.people[p.id] = p
            self._people_order.append(p.id)
            if emp_id:
                self.employers[emp_id].staff += 1

        # Generated individual lives up to indiv_count
        home_choices = (
            ("old-company-decks-3", 30), ("old-company-decks-1", 18),
            ("inner-rings-commons", 26), ("middle-rings-plaza", 18),
            ("outer-rings-terrace", 8),
        )
        emp_list = list(self.employers.values())
        for idx in range(len(self.content.residents), indiv_count):
            pid = f"res-{idx:04d}"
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
            skills_map = {self.rng.choice(skill_ids): self.rng.randint(180, 620) for _ in range(1 if self.rng.random() < 0.6 else 2)}
            emp_id, wage, job_title, work_place = None, 0, None, None
            if self.rng.random() < 0.90:
                chosen = self.rng.choice(emp_list)
                emp_id, wage, job_title, work_place = chosen.id, chosen.wage, f"{chosen.name} staff", chosen.place
                chosen.staff += 1
                skills_map.setdefault(chosen.skill_id, self.rng.randint(120, 320))
            wf_h = self.rng.choice((6, 7, 8, 9, 13))
            ties = [[self.rng.choice(self._people_order), "neighbor", self.rng.randint(8, 40)] for _ in range(2 if self._people_order else 0)]
            p = Person(
                id=pid, name=generate_name(self.rng), age=generate_age(self.rng),
                written=False, home=home, place=home, to=None, depart_min=0, arrive_min=None,
                doing="sleep", employer=emp_id, money=money, deposit=0,
                skills=skills_map, ties=ties, ambition=generate_ambition(self.rng),
                health=82 + self.rng.randint(0, 18), fed_today=0,
                seeking=(emp_id is None), job_title=job_title, wage=wage,
                routine=Routine(
                    days_mask=0b0111111 if home.startswith("old-company") else 0b0011111,
                    work_start_hour=wf_h, work_end_hour=wf_h + 8,
                    sleep_start_hour=(wf_h - 9) % 24, sleep_end_hour=(wf_h - 1) % 24,
                    work_place=work_place, home_place=home,
                ),
                goal_peak_savings=money,
            )
            self.people[pid] = p
            self._people_order.append(pid)

        # Build exact cohorts for the remaining population
        group_pop = self.total_population - len(self.people)
        self.cohorts = build_cohorts(group_pop, TOTAL_SHARES, self.rng)
        for c in self.cohorts.values():
            eid = TRADE_TO_EMPLOYER.get(c.trade)
            if eid and eid in self.employers:
                self.employers[eid].staff += c.employed

        # Align target_staff with actual cohort-backed staffing (no phantom 67k vacancies on specialty desks)
        cohort_emps = {TRADE_TO_EMPLOYER.get(c.trade) for c in self.cohorts.values() if c.employed > 0}
        for e in self.employers.values():
            if e.id not in cohort_emps:
                e.target_staff = max(e.min_staff, e.staff)
            elif e.staff > e.target_staff:
                e.target_staff = e.staff

        # Initialize 60,000 numbered Founding Shares matching cohort holdings
        self.shares = ShareRegistry.from_cohorts(self.cohorts, TOTAL_SHARES)

        # Seed real deposits into Ceres Credit Union
        credit = self.employers["ceres-credit"]
        for p in self.people.values():
            if p.money >= 1000:
                amt = (p.money - 600) // 2
                if amt >= 200:
                    p.money -= amt
                    p.deposit += amt
                    credit.cash += amt
        for c in self.cohorts.values():
            if c.deposit > 0:
                credit.cash += c.deposit

        # Size USNA Belt Finance Corp so USNA holds ~30% of Ceres's finance at start!
        # Finance pool = credit union cash + all corporate/utility equity cash held by USNA
        local_finance = credit.cash
        usna = self.employers["usna-finance"]
        # Solve: usna_cash / (local_finance + usna_cash) == 0.30  =>  usna_cash = (30 / 70) * local_finance
        usna.cash = (local_finance * 30) // 70
        self.usna_finance_start_share = round(usna.cash / max(1, local_finance + usna.cash), 4)

        # Initialize the 2151-2181 Water Agreement (ends 14 August 2181 = day 365)
        # Yearly call = 100 * scale * 365 (~109.5M t/yr at 1.5M pop, ~50% of exportable surplus)
        # Fixed price = 18 scrip/t (below Belt market ~24-30 scrip/t)
        self.water_contract = WaterContract(
            id="water-agreement-2151",
            seller="occator-refinery",
            buyer="usna-finance",
            yearly_quota=int(100 * s) * 365,
            fixed_price=18,
            start_day=0,
            end_day=365,
        )

        self.initial_money = self._total_internal_money()
        self._pick_tracked_residents()

        self._emit(
            "opening", "docks-concourse", [], [],
            f"Ceres opens on 2180-08-14 with {self.total_population:,} residents, {TOTAL_SHARES:,} founding shares, and {100*self.usna_finance_start_share:.1f}% USNA finance.",
        )

    def _pick_tracked_residents(self) -> None:
        preferred = ["tunde-bhatt", "leocadia-nwosu", "ishaan-okafor", "emeka-sorensen", "wanjiru-lindqvist"]
        chosen = [pid for pid in preferred if pid in self.people]
        for pid in self._people_order:
            if len(chosen) >= 5:
                break
            if pid not in chosen:
                chosen.append(pid)
        self.tracked_ids = chosen[:5]
        self.tracked_logs = {pid: [] for pid in self.tracked_ids}
        self.tracked_owner_draws = {pid: 0 for pid in self.tracked_ids}

    # ------------------------------------------------------------------
    # Accounting (EXACT whole scrip conservation across individuals + cohorts + firms)
    # ------------------------------------------------------------------
    def _total_internal_money(self) -> int:
        return (
            sum(p.money for p in self.people.values())
            + sum(c.money for c in self.cohorts.values())
            + sum(e.cash for e in self.employers.values())
        )

    def _get_balance(self, account: str) -> int:
        if account.startswith("cohort:"):
            return self.cohorts[account[7:]].money
        if account in self.people:
            return self.people[account].money
        return self.employers[account].cash

    def _add_balance(self, account: str, delta: int) -> None:
        if account.startswith("cohort:"):
            self.cohorts[account[7:]].money += delta
        elif account in self.people:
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
                "deposit", "loan-repayment", "council-budget", "water-royalty-proxy", "usna-equity-dividend",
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
        live_pop = len(self.people) + sum(c.count for c in self.cohorts.values())
        if live_pop != self.total_population:
            raise AssertionError(f"Population mismatch: live={live_pop} expected={self.total_population}")
        total = self._total_internal_money()
        expected = self.initial_money + self.money_in - self.money_out
        if total != expected:
            raise AssertionError(f"Money out of balance: internal={total} expected={expected}")
        self.shares.check_invariants(TOTAL_SHARES)
        for p in self.people.values():
            if p.money < 0:
                raise AssertionError(f"Negative person cash: {p.id}={p.money}")
        for c in self.cohorts.values():
            if c.count < 0 or c.money < 0 or c.deposit < 0 or c.shares < 0:
                raise AssertionError(f"Invalid cohort: {c.id}")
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
            "seq": self.event_seq, "time": self._current_iso(), "kind": kind,
            "place": place, "people": people, "employers": employers, "text": text,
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
    # Lazy Promotion from Cohort -> Full Individual (exact, idempotent)
    # ------------------------------------------------------------------
    def promote_from_cohort(self, cohort_id: str, person_id: str) -> Person | None:
        if person_id in self.people:
            return self.people[person_id]
        c = self.cohorts.get(cohort_id)
        if c is None or c.count <= 0:
            return None

        cash = c.money // c.count
        dep = c.deposit // c.count
        emp_take = 1 if c.employed > 0 and (c.employed >= c.count or c.trade != "unemployed") else 0
        c.count -= 1
        c.money -= cash
        c.deposit -= dep
        if emp_take:
            c.employed -= 1
        if c.shares > 0:
            cert = self.shares.split_out_one(c.account_id, person_id)
            if cert is not None:
                c.shares -= 1
        else:
            cert = None

        home = RING_HOME_PLACE[c.ring]
        emp_id = TRADE_TO_EMPLOYER.get(c.trade) if emp_take else None
        if emp_id and emp_id not in self.employers:
            emp_id = None
        skill_id = TRADE_TO_SKILL[c.trade]
        p = Person(
            id=person_id, name=generate_name(self.rng), age=age_for_band(c.age_band, self.rng),
            written=False, home=home, place=home, to=None, depart_min=0, arrive_min=None,
            doing="sleep", employer=emp_id, money=cash, deposit=dep,
            skills={skill_id: 340 if emp_id else 180}, ties=[], ambition=generate_ambition(self.rng),
            health=88, fed_today=0, seeking=(emp_id is None),
            job_title=f"{self.employers[emp_id].name} staff" if emp_id else None,
            wage=self.employers[emp_id].wage if emp_id else 0,
            routine=Routine(
                days_mask=0b0111111 if c.ring == "company-decks" else 0b0011111,
                work_start_hour=8, work_end_hour=16, sleep_start_hour=23, sleep_end_hour=7,
                work_place=self.employers[emp_id].place if emp_id else None, home_place=home,
            ),
            goal_peak_savings=cash + dep,
        )
        self.people[person_id] = p
        self._people_order.append(person_id)
        self.promoted_count += 1
        note = f"Entered full tracking from station group {c.id}"
        if cert is not None:
            note += f" holding founding share #{cert}"
        self._note_choice(p, note + ".")
        return p

    # ------------------------------------------------------------------
    # Time Advancement (canonical hourly boundaries)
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
        return self.cpu_seconds if self._adv_t0 is None else self.cpu_seconds + (time.perf_counter() - self._adv_t0)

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
            if self.day % 365 == 0:
                self._snapshot_year()
        tp0 = time.perf_counter()
        self._tick_people_positions(total_min, hour_of_day, dow)
        self.indiv_cpu_seconds += time.perf_counter() - tp0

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
                p.place, p.to, p.arrive_min = p.to, None, None
            if p.doing == "away":
                continue
            if p.sick_days > 0:
                desired_place, desired_doing = ("clinic-spinning-ward" if p.health < 55 else p.home), "sick"
            elif p.training_days_left > 0:
                eid = SKILL_EMPLOYER.get(p.training_skill or "", "hiring-hall")
                desired_place = self.employers[eid].place if eid in self.employers else "hiring-hall"
                desired_doing = "train"
            else:
                r = p.routine
                s0, s1 = r.sleep_start_hour, r.sleep_end_hour
                in_sleep = (s0 <= hour < s1) if s0 < s1 else (hour >= s0 or hour < s1)
                if in_sleep:
                    desired_place, desired_doing = r.home_place, "sleep"
                elif bool(r.days_mask & (1 << dow)) and p.employer is not None and (r.work_start_hour <= hour < r.work_end_hour) and r.work_place:
                    desired_place, desired_doing = r.work_place, "work"
                elif hour in (12, 18) and p.money >= food_price:
                    desired_place, desired_doing = "wanjiru-counter", "leisure"
                elif p.seeking and 9 <= hour <= 12:
                    desired_place, desired_doing = "hiring-hall", "leisure"
                else:
                    desired_place = r.home_place if hour >= 20 or hour < 7 else "docks-concourse"
                    desired_doing = "leisure"
            if p.to is None and p.place != desired_place:
                p.to = desired_place
                p.depart_min = total_min
                p.arrive_min = total_min + max(1, travel.get(p.place, {}).get(desired_place, 8))
                p.doing = "travel"
            elif p.to is None:
                p.doing = desired_doing

    # ------------------------------------------------------------------
    # Ships
    # ------------------------------------------------------------------
    def _tick_ships(self, total_min: int) -> None:
        for ship in self.ships.values():
            if ship.state == "docked" and total_min >= ship.next_depart_min:
                self._try_depart_ship(ship, total_min)
            elif ship.state == "outbound" and total_min >= ship.state_until_min:
                ship.state, ship.state_until_min = "away", ship.arrive_min - MINUTES_PER_DAY
            elif ship.state == "away" and total_min >= ship.state_until_min:
                delay_days = self._check_ship_delay(ship, inbound=True)
                if delay_days > 0:
                    ship.arrive_min += delay_days * MINUTES_PER_DAY
                    ship.delayed_days += delay_days
                    ship.state_until_min = ship.arrive_min - MINUTES_PER_DAY
                else:
                    ship.state, ship.state_until_min = "inbound", ship.arrive_min
            elif ship.state == "inbound" and total_min >= ship.state_until_min:
                self._arrive_ship(ship, total_min)

    def _check_ship_delay(self, ship: Ship, inbound: bool) -> int:
        yard = self.employers["repair-yard"]
        risk = (0.12 if inbound else 0.14) + (0.20 if (yard.status != "open" or yard.equipment_health < 70) else 0.0)
        if self.goods["parts"].stock < int(self.goods["parts"].used_per_day * 4):
            risk += 0.18
        return self.rng.randint(3, 10) if self.rng.random() < risk else 0

    def _try_depart_ship(self, ship: Ship, total_min: int) -> None:
        delay_days = self._check_ship_delay(ship, inbound=False)
        if delay_days > 0 and ship.delayed_days < 21:
            ship.next_depart_min = total_min + delay_days * MINUTES_PER_DAY
            ship.state_until_min = ship.next_depart_min
            ship.delayed_days += delay_days
            return
        ship.delayed_days = 0
        self._depart_ship(ship, total_min)

    def _depart_ship(self, ship: Ship, total_min: int) -> None:
        if ship.open_berth_pay > 0 and not ship.hired_hand_ids:
            cand = self._find_berth_candidate(ship)
            if cand:
                if cand.employer:
                    old_e = self.employers[cand.employer]
                    old_e.staff = max(0, old_e.staff - 1)
                    cand.employer, cand.wage, cand.job_title, cand.routine.work_place = None, 0, None, None
                cand.doing, cand.ship_id, cand.seeking, cand.to, cand.arrive_min = "away", ship.id, False, None, None
                ship.hired_hand_ids.append(cand.id)
                self._note_choice(cand, f"Signed onto {ship.name} for {ship.open_berth_pay} scrip on return.")
        for cid in ship.crew_ids:
            p = self.people.get(cid)
            if p and p.doing != "away":
                p.doing, p.ship_id, p.to, p.arrive_min = "away", ship.id, None, None
        water = self.goods["water"]
        ice_paused = self._is_ice_export_paused()
        ship.cargo_water = 0
        if not ice_paused and water.stock > int(water.used_per_day * 7):
            cap = int(95 * self.scale) if ship.kind == "scheduled" else int(35 * self.scale)
            ship.cargo_water = self._consume_good("water", min(cap, water.stock - int(water.used_per_day * 7)))
        ship.state, ship.last_depart_min = "outbound", total_min
        ship.arrive_min = total_min + max(3, ship.voyage_days) * MINUTES_PER_DAY
        ship.state_until_min = total_min + MINUTES_PER_DAY
        self._emit("ship", ship.berth, ship.crew_ids + ship.hired_hand_ids, [], f"{ship.name} departed on a {ship.voyage_days}-day run carrying {ship.cargo_water:,} t water.")

    def _find_berth_candidate(self, ship: Ship) -> Person | None:
        best, best_score = None, -1
        for p in self.people.values():
            if p.doing == "away" or p.sick_days > 0 or p.training_days_left > 0 or p.id in ship.crew_ids or p.id in ship.hired_hand_ids:
                continue
            if p.ambition != "save-for-berth" and not p.seeking:
                continue
            score = (40 if p.ambition == "save-for-berth" else 0) + (35 if p.seeking else 0) + (15 if p.wage < 45 else 0)
            if score > best_score:
                best, best_score = p, score
        return best

    def _arrive_ship(self, ship: Ship, total_min: int) -> None:
        ship.state = "docked"
        ship.voyages_done += 1
        ship.next_depart_min = total_min + ship.dock_stay_days * MINUTES_PER_DAY
        ship.state_until_min = ship.next_depart_min
        ship.arrive_min = None
        ship.delayed_days = 0
        if ship.cargo_water > 0:
            price = max(18, int(round(self.goods["water"].base_price * self.belt_demand)))
            got = self._transfer(OFF_STATION, "occator-refinery", ship.cargo_water * price, "water-export")
            self.water_export_rev_month += got
            ship.cargo_water = 0
        ship_emp = self.employers["salvage-second-thought" if ship.id == "second-thought" else "shipping-lines"]
        if ship.id == "second-thought":
            sp = int(14 * self.scale) + self.rng.randint(2, 12)
            self._produce_good("parts", sp)
            self._transfer(OFF_STATION, ship_emp.id, int(2400 * self.scale * self.belt_demand), "salvage")
        else:
            self._transfer(OFF_STATION, ship_emp.id, int((1600 if ship.kind == "scheduled" else 1350) * self.scale * self.belt_demand), "freight")
            self._transfer(OFF_STATION, "port-office", int(260 * self.scale), "berth-fee")
        for cid in ship.crew_ids:
            p = self.people.get(cid)
            if p:
                p.ship_id, p.doing, p.place = None, "leisure", ship.berth
        hands = list(ship.hired_hand_ids)
        ship.hired_hand_ids = []
        for cid in hands:
            p = self.people.get(cid)
            if not p:
                continue
            p.ship_id, p.doing, p.place, p.seeking = None, "leisure", ship.berth, True
            paid = self._transfer(ship_emp.id, p.id, ship.open_berth_pay, "voyage-pay")
            if paid < ship.open_berth_pay and ship.id != "patient-margin":
                paid += self._transfer(OFF_STATION, p.id, ship.open_berth_pay - paid, "voyage-pay")
            self._note_choice(p, f"Returned on {ship.name} and collected {paid} scrip voyage pay.")

    def _is_ice_export_paused(self) -> bool:
        return self.pause_ice_exports_range is not None and self.pause_ice_exports_range[0] <= self.day < self.pause_ice_exports_range[1]

    def _is_half_power(self) -> bool:
        return self.half_power_range is not None and self.half_power_range[0] <= self.day < self.half_power_range[1]

    # ------------------------------------------------------------------
    # Daily Economy Tick
    # ------------------------------------------------------------------
    def _tick_day(self, dow: int) -> None:
        # Water agreement expiry / renewal check on 14 August 2181 (day 365)
        wc = self.water_contract
        if wc is not None and wc.active and self.day >= wc.end_day:
            if self.renew_water_contract:
                wc.end_day += 365 * 30
                wc.renewed = True
                wc.called_this_year = 0
                self._emit("contract", "port-office", [], ["occator-refinery", "usna-finance"],
                           "The 2151 water agreement was renewed for another 30 years at 18 scrip/t.")
            else:
                wc.active = False
                self._emit("contract", "port-office", [], ["occator-refinery", "usna-finance"],
                           "The 2151 water agreement expired on 2181-08-14; American buyers now pay market rate.")
        elif wc is not None and wc.active and self.day > 0 and (self.day % 365 == 0):
            wc.called_this_year = 0
            wc.year_index += 1

        seasonal = 1.0 + 0.14 * math.sin(2.0 * math.pi * self.day / 180.0)
        shock = self.rng.uniform(-0.035, 0.035)
        self.belt_demand = max(0.65, min(1.35, 0.86 * self.belt_demand + 0.14 * seasonal + shock))

        for g in self.goods.values():
            g.made_today, g.used_today, g.shortage_today = 0, 0, False
        for e in self.employers.values():
            e.revenue_today, e.payroll_today = 0, 0

        self._deliver_pending_imports()
        self._tick_equipment_wear()
        self._run_production_and_trade()
        self._run_council_and_air()

        tg0 = time.perf_counter()
        self._run_cohorts_day(dow)
        self.group_cpu_seconds += time.perf_counter() - tg0

        ti0 = time.perf_counter()
        self._run_residents_day(dow)
        self._run_credit_day()
        self._run_labor_market()
        self.indiv_cpu_seconds += time.perf_counter() - ti0

        self._run_imports()
        self._update_prices()

        for gid, g in self.goods.items():
            if g.shortage_today:
                g.shortage_days += 1
                self.shortages_month[gid] = self.shortages_month.get(gid, 0) + 1

        if self.day % 30 == 0:
            self._run_monthly_shares_and_proxies()
            self._run_capital_reinvestment()
            self._distribute_owner_profits()
            self._pay_deposit_interest()

        if self.day % 365 == 0:
            self._run_yearly_inheritance()

    def _run_cohorts_day(self, dow: int) -> None:
        food_price = self.goods["food"].price
        pw_bill = max(1, self.goods["power"].price // 2)
        wt_bill = max(1, self.goods["water"].price // 4)
        work_day = dow < 6
        wanjiru_open = self.employers["wanjiru-counter"].status != "failed"
        do_util = (self.day % 3 == 0)
        do_dep = (self.day % 7 == 3)
        credit_cash = self.employers["ceres-credit"].cash

        for c in self.cohorts.values():
            if c.count <= 0:
                continue
            acct = c.account_id
            eid = TRADE_TO_EMPLOYER.get(c.trade)
            if work_day and eid and c.employed > 0:
                emp = self.employers[eid]
                if emp.status != "failed":
                    eff_w = c.employed if c.ring == "company-decks" else (c.employed * 5) // 6
                    self._transfer(emp.id, acct, eff_w * int(emp.wage * (0.75 if emp.hours_cut else 1.0)), "payroll")

            want_meals = c.count * 2
            aff = c.money // max(1, food_price)
            if aff < want_meals and c.deposit > 0 and credit_cash > 0:
                pull = min(c.deposit, (want_meals - aff) * food_price, self.employers["ceres-credit"].cash)
                if pull > 0:
                    self._transfer("ceres-credit", acct, pull, "deposit-withdrawal")
                    c.deposit -= pull
                    aff = c.money // max(1, food_price)
            buy_meals = min(want_meals, aff)
            if buy_meals > 0:
                got = self._consume_good("food", buy_meals)
                if got > 0:
                    if wanjiru_open:
                        wc_qty = got // 4
                        v_qty = got - wc_qty
                        if wc_qty > 0:
                            wc_cost = wc_qty * food_price
                            self._transfer(acct, "wanjiru-counter", wc_cost, "food")
                            self._transfer("wanjiru-counter", "ceres-vats", (wc_cost * 72) // 100, "wholesale-food")
                        if v_qty > 0:
                            self._transfer(acct, "ceres-vats", v_qty * food_price, "food")
                    else:
                        self._transfer(acct, "ceres-vats", got * food_price, "food")

            landlord = "deck-housing" if c.ring == "company-decks" else "ring-housing"
            if self.employers[landlord].status != "failed":
                due_rent = c.count * c.rent_per_day
                paid = self._transfer(acct, landlord, due_rent, "rent")
                if paid < due_rent and c.deposit > 0 and self.employers["ceres-credit"].cash > 0:
                    pull = min(c.deposit, due_rent - paid, self.employers["ceres-credit"].cash)
                    if pull > 0:
                        self._transfer("ceres-credit", acct, pull, "deposit-withdrawal")
                        c.deposit -= pull
                        self._transfer(acct, landlord, due_rent - paid, "rent")

            # Smooth daily residential power & water usage (no artificial 72h sawtooth wave!)
            pw_q = c.count // 3
            if pw_q > 0:
                pw_got = self._consume_good("power", pw_q)
                if pw_got > 0:
                    self._transfer(acct, "ceres-power", pw_got * pw_bill, "power-bill")
                wt_got = self._consume_good("water", pw_q)
                if wt_got > 0:
                    self._transfer(acct, "occator-refinery", wt_got * wt_bill, "water-buy")

            if do_dep:
                cushion = c.count * (650 if c.ring != "outer" else 1800)
                if c.money > cushion + c.count * 200:
                    moved = self._transfer(acct, "ceres-credit", (c.money - cushion) // 3, "deposit")
                    c.deposit += moved

    def _effective_staff(self, eid: str) -> float:
        e = self.employers[eid]
        if e.status == "failed" or e.staff <= 0:
            return 0.0
        eq_mult = 0.55 + 0.45 * (e.equipment_health / 100.0)
        return float(e.staff) * (0.75 if e.hours_cut else 1.0) * eq_mult * e.productivity_bonus

    def _tick_equipment_wear(self) -> None:
        if self.day % 7 != 1:
            return
        for e in self.employers.values():
            if e.status == "failed" or e.kind not in ("refinery", "power", "vats", "yard", "air", "bots", "clinic"):
                continue
            e.equipment_health = max(30, e.equipment_health - self.rng.randint(2, 5))
            if e.equipment_health < 74 and self.rng.random() < (76 - e.equipment_health) * 0.009:
                parts_need = max(2, int(round(3.5 * self.scale)))
                got = self._consume_good("parts", parts_need)
                if got > 0:
                    self._transfer(e.id, "repair-yard", got * self.goods["parts"].price, "parts-buy")
                e.equipment_health = min(96, e.equipment_health + 18) if got >= parts_need else max(25, e.equipment_health - 10)
            elif e.equipment_health < 84 and e.cash >= self.goods["parts"].price * max(1, int(round(2 * self.scale))):
                got = self._consume_good("parts", max(1, int(round(2 * self.scale))))
                if got > 0:
                    self._transfer(e.id, "repair-yard", got * self.goods["parts"].price, "parts-buy")
                    e.equipment_health = min(100, e.equipment_health + 10)

    def _deliver_pending_imports(self) -> None:
        for g in self.goods.values():
            if g.pending_import_qty > 0 and self.day >= g.pending_import_day:
                if self.rng.random() < 0.16:
                    delay = self.rng.randint(4, 10)
                    g.pending_import_day += delay
                else:
                    self._produce_good(g.id, g.pending_import_qty)
                    g.pending_import_qty, g.pending_import_day = 0, -1

    def _throttle_factor(self, good_id: str, max_days: float) -> float:
        g = self.goods[good_id]
        ratio = g.stock / max(1.0, g.used_per_day * max_days)
        if ratio >= 1.0:
            return 0.15
        if ratio >= 0.85:
            return max(0.35, (1.0 - ratio) / 0.15)
        return 1.0

    def _run_production_and_trade(self) -> None:
        s = self.scale
        docked_ships = sum(1 for sh in self.ships.values() if sh.state == "docked")
        demand_mult = self.belt_demand * (0.78 + 0.07 * docked_ships)

        deck_res = sum(1 for p in self.people.values() if p.home.startswith("old-company"))
        ring_res = sum(1 for p in self.people.values() if p.home in ("inner-rings-commons", "middle-rings-plaza", "outer-rings-terrace"))
        for c in self.cohorts.values():
            if c.ring == "company-decks":
                deck_res += c.count
            else:
                ring_res += c.count

        # 1. Power grid (proportional dispatch with sufficient reserve capacity; halved during half_power shock!)
        pwr_emp = self.employers["ceres-power"]
        if pwr_emp.status != "failed":
            power = self.goods["power"]
            # Realistic ~1.25x reserve margin (losing half the grid genuinely causes shortages!)
            max_cap = max(120, int(self._effective_staff("ceres-power") * 20))
            if self._is_half_power():
                max_cap = max(60, max_cap // 2)
            target_batt = max(int(800 * s), power.used_per_day * power.target_days)
            desired = int(round(power.used_per_day + (target_batt - power.stock) / 2.0))
            dispatch = _clamp(desired, int(max_cap * 0.20), max_cap)
            load_frac = dispatch / max(1, max_cap)
            parts_need = max(1, int(round(self._effective_staff("ceres-power") * 0.08 * max(0.5, load_frac))))
            parts_got = self._consume_good("parts", parts_need)
            if parts_got > 0:
                self._transfer(pwr_emp.id, "repair-yard", parts_got * self.goods["parts"].price, "parts-buy")
            ratio = 0.72 + 0.28 * (parts_got / parts_need)
            self._produce_good("power", int(round(dispatch * ratio)))

        # 2. Parts fabrication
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
            self._transfer(OFF_STATION, yard.id, int(st_full * 44 * demand_mult), "ship-repair")

        # 3. Water & Propellant + 2151-2181 Water Agreement (first call at fixed 18 scrip/t!)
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
            self._produce_good("water", int(st * 9.0 * ratio))

            if not self._is_ice_export_paused():
                water = self.goods["water"]
                domestic_floor = int(water.used_per_day * 8.0)
                market_price = max(20, int(round(water.base_price * (0.90 + 0.20 * self.belt_demand))))
                # A. American Water Agreement FIRST CALL (while active)
                wc = self.water_contract
                if wc is not None and wc.active and wc.called_this_year < wc.yearly_quota and water.stock > domestic_floor:
                    daily_call = min(int(100 * s), wc.yearly_quota - wc.called_this_year, water.stock - domestic_floor)
                    sold_c = self._consume_good("water", daily_call)
                    if sold_c > 0:
                        wc.called_this_year += sold_c
                        wc.total_called += sold_c
                        gross_c = sold_c * wc.fixed_price
                        self._transfer(OFF_STATION, ref.id, gross_c, "water-contract-export")
                        self.water_export_rev_month += gross_c
                        levy_pct = 0.24 if self.emergency_levy else 0.14
                        self._transfer(ref.id, "ceres-council", int(gross_c * levy_pct), "water-levy")
                # B. Open Belt market exports on remaining surplus above 9.5d domestic buffer
                # When local water is deeply discounted below market, Belt tankers buy larger batches to clear the glut
                buffer = int(water.used_per_day * 9.5)
                base_ord = int(140 * s * demand_mult) if (wc and wc.active) else int(240 * s * demand_mult)
                discount_mult = 2.6 if water.price < market_price // 2 else (1.6 if water.price < market_price else 1.0)
                export_order = int(base_ord * discount_mult)
                if water.stock > buffer:
                    sold_m = self._consume_good("water", min(export_order, water.stock - buffer))
                    if sold_m > 0:
                        gross_m = sold_m * market_price
                        self._transfer(OFF_STATION, ref.id, gross_m, "water-export")
                        self.water_export_rev_month += gross_m
                        levy_pct = 0.24 if self.emergency_levy else 0.14
                        self._transfer(ref.id, "ceres-council", int(gross_m * levy_pct), "water-levy")

        # 4. Food production
        vats = self.employers["ceres-vats"]
        if vats.status != "failed":
            throttle = self._throttle_factor("food", 14.0) if self.goods["food"].price <= self.goods["food"].base_price else 1.0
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
            self._produce_good("food", int(st * 19.0 * ratio))

        counter = self.employers["wanjiru-counter"]
        if counter.status != "failed":
            pwr_got = self._consume_good("power", max(1, int(self._effective_staff("wanjiru-counter") * 0.5)))
            if pwr_got > 0:
                self._transfer(counter.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")

        port = self.employers["port-office"]
        if port.status != "failed":
            self._transfer(OFF_STATION, port.id, int(self._effective_staff("port-office") * 48 * demand_mult), "berth-fee")

        hiring = self.employers["hiring-hall"]
        if hiring.status != "failed":
            fee_rev = int(self._effective_staff("hiring-hall") * 40 * demand_mult)
            self._transfer("occator-refinery", hiring.id, int(fee_rev * 0.50), "freight-handling")
            self._transfer(OFF_STATION, hiring.id, int(fee_rev * 0.50), "cargo-handling")

        claims = self.employers["claims-exchange"]
        if claims.status != "failed":
            self._transfer(OFF_STATION, claims.id, int(self._effective_staff("claims-exchange") * 60 * demand_mult), "claim-filing")

        clinic = self.employers["clinic-spinning-ward"]
        if clinic.status != "failed":
            st = self._effective_staff("clinic-spinning-ward")
            pwr_got = self._consume_good("power", max(1, int(st * 0.85)))
            sp_got = self._consume_good("parts", max(1, int(round(st * 0.08))))
            if pwr_got > 0:
                self._transfer(clinic.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
            if sp_got > 0:
                self._transfer(clinic.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
            self._transfer(OFF_STATION, clinic.id, int(st * 56 * self.belt_demand), "centrifuge-clinic")

        bots = self.employers["emeka-bots"]
        if bots.status != "failed":
            st = self._effective_staff("emeka-bots")
            sp_got = self._consume_good("parts", max(1, int(round(st * 0.16))))
            if sp_got > 0:
                self._transfer(bots.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
            rent_rev = int(st * 58)
            self._transfer("occator-refinery", bots.id, rent_rev // 2, "bot-rental")
            self._transfer("hiring-hall", bots.id, rent_rev - rent_rev // 2, "bot-rental")

        couriers = self.employers["amara-couriers"]
        if couriers.status != "failed":
            for cid in ("port-office", "claims-exchange", "repair-yard", "occator-refinery", "ring-housing"):
                cl = self.employers[cid]
                if cl.status != "failed" and cl.revenue_today > 200:
                    self._transfer(cid, couriers.id, max(1, int(cl.revenue_today * 0.03)), "courier-fee")

        for hid, rc in (("deck-housing", deck_res), ("ring-housing", ring_res)):
            h = self.employers[hid]
            if h.status != "failed":
                pwr_got = self._consume_good("power", max(1, rc // 6))
                sp_got = self._consume_good("parts", max(1, rc // 32) if hid == "ring-housing" else max(1, rc // 40))
                if pwr_got > 0:
                    self._transfer(h.id, "ceres-power", pwr_got * self.goods["power"].price, "power-bill")
                if sp_got > 0:
                    self._transfer(h.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")

    def _run_council_and_air(self) -> None:
        council = self.employers["ceres-council"]
        air = self.employers["ishaan-air-plant"]
        reg = self.employers["civic-registry"]
        own_reserve = int(council.staff * council.wage * 2.5)

        if air.status == "failed":
            restart_cost = max(int(12000 * self.scale), air.target_staff * air.wage * 6)
            if council.cash >= restart_cost + own_reserve:
                self._transfer(council.id, air.id, restart_cost, "council-budget")
                air.status, air.loss_days, air.hours_cut = "open", 0, False
                air.wage = max(air.wage, 54)
                air.equipment_health = max(65, air.equipment_health)
                self._emit("air", air.place, [], [council.id, air.id], f"Ceres Council reopened Air Plant & Scrubbers with {restart_cost:,} scrip.")

        if (self.air_health < 88.0 or (air.status != "failed" and air.cash < air.staff * air.wage * 4)) and not self.emergency_levy:
            self.emergency_levy, self.emergency_levy_days = True, 0
            self._emit("air", "outer-rings-terrace", [], [council.id, air.id], f"Ceres Council passed an emergency Air Right levy (air {self.air_health:.0f}%).")
        elif self.emergency_levy:
            self.emergency_levy_days += 1
            if self.air_health >= 95.0 and air.cash >= air.staff * air.wage * 12 and self.emergency_levy_days >= 20:
                self.emergency_levy = False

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

        parts_need = max(1, int(2.6 * self.scale))
        pwr_need = max(1, int(12 * self.scale))
        air_need = int(air.target_staff * air.wage * 1.12) + parts_need * self.goods["parts"].price + pwr_need * self.goods["power"].price if air.status != "failed" else 0
        reg_need = int(reg.target_staff * reg.wage * 1.06) if reg.status != "failed" else 0
        dist = max(0, council.cash - own_reserve)
        tot_need = air_need + reg_need
        if tot_need > 0 and dist > 0:
            sc = min(1.0, dist / tot_need)
            if air_need > 0:
                self._transfer(council.id, air.id, int(air_need * sc), "council-budget")
            if reg_need > 0:
                self._transfer(council.id, reg.id, int(reg_need * sc), "council-budget")

        if air.status != "failed":
            st = self._effective_staff("ishaan-air-plant")
            sp_got = self._consume_good("parts", parts_need)
            p_got = self._consume_good("power", pwr_need)
            if sp_got > 0:
                self._transfer(air.id, "repair-yard", sp_got * self.goods["parts"].price, "parts-buy")
            if p_got > 0:
                self._transfer(air.id, "ceres-power", p_got * self.goods["power"].price, "power-bill")
            eff = 0.5 * min(1.0, st / max(1, air.target_staff)) + 0.25 * (sp_got / parts_need) + 0.25 * (p_got / pwr_need)
            if eff >= 0.80:
                self.air_health = min(100.0, self.air_health + 1.4)
            elif eff >= 0.58:
                self.air_health = max(0.0, self.air_health - 0.5)
            else:
                self.air_health = max(0.0, self.air_health - 2.4)
        else:
            self.air_health = max(0.0, self.air_health - 4.0)

    # ------------------------------------------------------------------
    # Founding Shares: Monthly Royalties, Duty Shifts, Proxies & Rare Ruin Sales
    # ------------------------------------------------------------------
    def _run_monthly_shares_and_proxies(self) -> None:
        # 1. Expire 12-month proxies first so votes can revert cleanly
        self.shares.expire_proxies(self.day)

        # 2. Water royalty pool: 18% of monthly water export revenue split across 60,000 certificates
        ref = self.employers["occator-refinery"]
        pool = min(ref.cash // 2, int(self.water_export_rev_month * 0.18))
        per_share = pool // TOTAL_SHARES if pool > 0 else 0
        self.last_water_royalty_per_share = per_share
        self.water_export_rev_month = 0

        if per_share > 0:
            for r in self.shares.ranges:
                amt = r.count * per_share
                if r.proxy is not None and r.proxy in self.employers:
                    # Water money repays proxy company's advance first
                    self._transfer(ref.id, r.proxy, amt, "water-royalty-proxy")
                else:
                    self._transfer(ref.id, r.holder, amt, "water-royalty")

        # 3. Duty clause: 1 shift/month per share (serious work it; checked-out pay a newcomer!)
        duty_fee = 44
        newcomer_cohorts = [c for c in self.cohorts.values() if not c.shareholder and c.ring == "company-decks" and c.count > 0]
        if not newcomer_cohorts:
            newcomer_cohorts = [c for c in self.cohorts.values() if not c.shareholder and c.count > 0]
        nc_idx = 0
        worked_m = 0
        hired_m = 0
        for c in self.cohorts.values():
            if not c.shareholder or c.shares <= 0:
                continue
            if c.serious:
                worked_m += c.shares
            else:
                hired_m += c.shares
                if newcomer_cohorts:
                    target = newcomer_cohorts[nc_idx % len(newcomer_cohorts)]
                    nc_idx += 1
                    self._transfer(c.account_id, target.account_id, c.shares * duty_fee, "duty-shift")
        self.shares.duty_worked_month = worked_m
        self.shares.duty_hired_month = hired_m
        self.shares.duty_worked_total += worked_m
        self.shares.duty_hired_total += hired_m

        # 4. Proxy signing for advances (checked-out families sign over votes for ~10 months water money)
        # Driven by holder cash liquidity vs company reserves (no steering!)
        adv_per_share = max(60, per_share * 10)
        usna = self.employers["usna-finance"]
        for c in self.cohorts.values():
            if not c.shareholder or c.shares <= 0 or c.serious or c.count <= 0:
                continue
            per_cap = (c.money + c.deposit) // c.count
            sign_rate = 0.16 if per_cap < 450 else (0.07 if per_cap < 1500 else 0.025)
            want = max(0, int(c.shares * sign_rate))
            if want <= 0:
                continue
            backer = usna if (self.rng.random() < 0.65 and usna.cash >= want * adv_per_share) else ref
            if backer.cash < adv_per_share:
                continue
            affordable = min(want, backer.cash // adv_per_share)
            signed = self.shares.grant_proxy(c.account_id, affordable, backer.id, self.day + 365)
            if signed > 0:
                self._transfer(backer.id, c.account_id, signed * adv_per_share, "proxy-advance")

        # 5. Very rare sale from ruin (holder nearly wiped out, selling 1-3 shares)
        sale_price = max(350, adv_per_share * 3)
        for c in self.cohorts.values():
            if not c.shareholder or c.shares <= 0 or c.count <= 0:
                continue
            per_cap = (c.money + c.deposit) // c.count
            if per_cap < 20 and self.rng.random() < 0.12:
                qty = min(c.shares, self.rng.randint(1, 4))
                if usna.cash >= qty * sale_price:
                    moved = self.shares.transfer_some(c.account_id, usna.id, qty, clear_proxy=True, new_serious=False)
                    if moved > 0:
                        c.shares -= moved
                        self._transfer(usna.id, c.account_id, moved * sale_price, "share-sale")
                        self.shares.sales_from_ruin += moved
                        self._emit("share", "claims-exchange", [], [usna.id],
                                   f"Ruined family cohort {c.id} sold {moved} founding share(s) to {usna.name} for {moved * sale_price:,} scrip.")

        # Record monthly vote snapshot
        self.shares.history.append({"day": self.day, **self.shares.vote_tally()})

    def _run_yearly_inheritance(self) -> None:
        """Whole-share generational inheritance (~3%/yr of older holders pass share whole to one heir)."""
        young_sh = [c for c in self.cohorts.values() if c.shareholder and c.age_band == "young" and c.count > 0]
        if not young_sh:
            return
        idx = 0
        for c in self.cohorts.values():
            if not c.shareholder or c.shares <= 0 or c.age_band != "old":
                continue
            pass_cnt = max(0, int(c.shares * 0.03))
            if pass_cnt > 0:
                heir = young_sh[idx % len(young_sh)]
                idx += 1
                moved = self.shares.transfer_some(c.account_id, heir.account_id, pass_cnt, clear_proxy=False, new_serious=c.serious)
                if moved > 0:
                    c.shares -= moved
                    heir.shares += moved
                    self.shares.inheritances += moved

    # ------------------------------------------------------------------
    # Explicit Owner Profit Distribution (fixes power company hoarding!)
    # ------------------------------------------------------------------
    def _distribute_owner_profits(self) -> None:
        family_cohorts = [c for c in self.cohorts.values() if c.shareholder and c.shares > 0]
        total_fam_shares = sum(c.shares for c in family_cohorts)
        for e in self.employers.values():
            if e.status == "failed" or e.kind in ("council", "registry", "air"):
                continue
            owners = self.owners.get(e.id)
            if not owners:
                continue
            reserve = max(int(12000 * self.scale), e.staff * e.wage * 22)
            if e.cash <= reserve + int(1000 * self.scale):
                continue
            # Utilities and USNA finance distribute higher share of surplus (no cash hoarding!)
            payout_pct = 75 if e.kind in ("power", "usna") else 50
            dist_pool = ((e.cash - reserve) * payout_pct) // 100
            if dist_pool <= 0:
                continue
            for owner_key, pct in owners.items():
                share_amt = (dist_pool * pct) // 100
                if share_amt <= 0:
                    continue
                if owner_key == "off-station":
                    self._transfer(e.id, OFF_STATION, share_amt, "usna-dividend")
                elif owner_key == "families":
                    if total_fam_shares > 0:
                        for c in family_cohorts:
                            part = (share_amt * c.shares) // total_fam_shares
                            if part > 0:
                                self._transfer(e.id, c.account_id, part, "family-dividend")
                elif owner_key.startswith("person:"):
                    pid = owner_key[7:]
                    if pid in self.people:
                        paid = self._transfer(e.id, pid, min(share_amt, 2000), "owner-draw")
                        if paid > 0:
                            self._note_choice(self.people[pid], f"Drew {paid} scrip profit from {e.name}.", tag="owner-draw")
                elif owner_key in self.employers and owner_key != e.id:
                    reason = "council-dividend" if owner_key == "ceres-council" else "usna-equity-dividend"
                    self._transfer(e.id, owner_key, share_amt, reason)

    def _run_capital_reinvestment(self) -> None:
        for e in self.employers.values():
            if e.status == "failed" or e.kind in ("council", "registry", "credit", "usna"):
                continue
            reserve = max(int(12000 * self.scale), e.staff * e.wage * 30)
            if e.cash > reserve + int(3000 * self.scale):
                budget = min(int(20000 * self.scale), (e.cash - reserve) // 4)
                spent = self._transfer(e.id, OFF_STATION, budget, "import-equipment")
                if spent > 0:
                    e.equipment_health = min(100, e.equipment_health + 16)
                    e.productivity_bonus = min(1.30, e.productivity_bonus + 0.012)

    def _run_residents_day(self, dow: int) -> None:
        food_price = self.goods["food"].price
        pw_bill = max(1, self.goods["power"].price // 2)
        wt_bill = max(1, self.goods["water"].price // 4)
        air_penalty = (82.0 - self.air_health) * 0.0009 if self.air_health < 82 else 0.0
        do_util = (self.day % 3 == 0)
        do_weekly = (self.day % 7 == 0)
        do_deposit = (self.day % 7 == 3)
        owned_open = {e.owner_id for e in self.employers.values() if e.owner_id and e.status != "failed"} if do_weekly else set()

        for p in self.people.values():
            p.fed_today = 0
            if p.sick_days > 0:
                p.sick_days -= 1
                paid = self._transfer(p.id, "clinic-spinning-ward", 25, "clinic-fee") if self.employers["clinic-spinning-ward"].status != "failed" else 0
                p.health = min(100, p.health + (12 if paid > 0 else 5))
                if p.sick_days == 0:
                    self._note_choice(p, "Recovered from illness and returned to work.")
            elif p.doing != "away":
                risk = 0.0018 + air_penalty + (0.015 if p.missed_meals >= 2 else 0.0) + (0.0006 if p.home == "old-company-decks-1" else 0.0)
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
                    self._note_choice(p, f"Finished apprenticeship in {sname}.")
                    self._emit("skill", p.place, [p.id], [], f"{p.name} completed training in {sname}.")

            meal_included = False
            if p.employer and p.doing != "away" and p.sick_days == 0 and p.training_days_left == 0:
                e = self.employers[p.employer]
                if e.status != "failed" and (p.routine.days_mask & (1 << dow)):
                    paid = self._transfer(e.id, p.id, int(p.wage * (0.75 if e.hours_cut else 1.0)), "payroll")
                    if paid > 0:
                        meal_included = e.includes_meal
                        if p.owns_bot:
                            self._transfer("occator-refinery", p.id, 14, "bot-dividend")
                    else:
                        e.loss_days += 1

            p.unemployed_days = p.unemployed_days + 1 if (p.employer is None and p.doing != "away") else 0
            meals_to_buy = 1 if meal_included else 2
            if meal_included and self._consume_good("food", 1) > 0:
                p.fed_today += 1
            for _ in range(meals_to_buy):
                if p.doing == "away":
                    p.fed_today += 1
                    continue
                if p.money >= food_price and self._consume_good("food", 1) > 0:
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
                            p.rent_arrears += 1
                            p.credit_score = max(10, p.credit_score - 2)
                            if p.rent_arrears >= 7:
                                self._evict_or_downgrade(p)
                        else:
                            p.rent_arrears = max(0, p.rent_arrears - 1)
                if do_util:
                    if self._consume_good("power", 1) > 0 and p.money >= pw_bill:
                        self._transfer(p.id, "ceres-power", pw_bill, "power-bill")
                    if self._consume_good("water", 1) > 0 and p.money >= wt_bill:
                        self._transfer(p.id, "occator-refinery", wt_bill, "water-buy")

            if do_weekly and p.doing != "away":
                self._pursue_ambition(p, owned_open)
            if do_deposit and p.money > 900:
                cushion = 650 if p.home != "outer-rings-terrace" else 1800
                if p.money > cushion + 200:
                    moved = self._transfer(p.id, "ceres-credit", (p.money - cushion) // 3, "deposit")
                    p.deposit += moved

    def _evict_or_downgrade(self, p: Person) -> None:
        if RING_RANK.get(p.home, 0) > 0:
            nh = "inner-rings-commons" if RING_RANK[p.home] >= 2 else "old-company-decks-3"
            p.home, p.routine.home_place, p.rent_arrears = nh, nh, 0
            self._note_choice(p, f"Moved down to {self.places[nh].name} on rent arrears.")
        else:
            if p.home != "old-company-decks-1":
                p.home, p.routine.home_place = "old-company-decks-1", "old-company-decks-1"
                self._note_choice(p, "Lost bunk pod on arrears and shifted to Deck 1.")
            p.rent_arrears = 0

    def _pursue_ambition(self, p: Person, owned_open: set[str]) -> None:
        if p.ambition == "move-up-ring" and p.employer and p.home in HOUSING_LADDER:
            idx = HOUSING_LADDER.index(p.home)
            if idx < len(HOUSING_LADDER) - 1:
                nh = HOUSING_LADDER[idx + 1]
                nr = RENT_BY_PLACE[nh]
                if p.wage >= nr + 14 and (p.money + p.deposit) >= nr * 50:
                    p.home, p.routine.home_place = nh, nh
                    self._note_choice(p, f"Upgraded housing to {self.places[nh].name}.")
                    return
        if p.id not in owners_or_empty(owned_open) and p.ambition == "learn-trade" and p.training_days_left == 0 and p.sick_days == 0:
            for sid, sdef in self.content.skills.items():
                if p.skills.get(sid, 0) < 320 and p.money >= sdef.apprentice_fee + 260:
                    me = SKILL_EMPLOYER.get(sid, "hiring-hall")
                    if self._transfer(p.id, me, sdef.apprentice_fee, "training-fee") == sdef.apprentice_fee:
                        p.training_skill, p.training_days_left = sid, 7
                        self._note_choice(p, f"Paid {sdef.apprentice_fee} scrip to apprentice in {sdef.name}.")
                        return

    def _run_credit_day(self) -> None:
        credit = self.employers["ceres-credit"]
        total_dep = sum(p.deposit for p in self.people.values()) + sum(c.deposit for c in self.cohorts.values())
        active: list[Loan] = []
        for ln in self.loans:
            if ln.status != "active":
                continue
            due = min(ln.daily_payment, ln.remaining)
            paid = self._transfer(ln.borrower_id, credit.id, due, "loan-repayment")
            if paid >= due:
                ln.remaining -= paid
                ln.missed_days = 0
                if ln.remaining <= 0:
                    ln.status = "repaid"
                    continue
            else:
                ln.missed_days += 1
                if ln.missed_days >= 10:
                    ln.status = "defaulted"
                    self.defaults_total += 1
                    self.defaults_month += 1
                    continue
            active.append(ln)
        self.loans = active

        if credit.status == "failed":
            return
        lendable = credit.cash - int(total_dep * 0.15)
        if lendable < 220:
            return
        ab = {ln.borrower_id for ln in self.loans}
        issued = 0
        for p in self.people.values():
            if issued >= 20 or lendable < 220:
                break
            if p.doing == "away" or p.id in ab or p.credit_score < 55:
                continue
            if p.money < 60 and p.rent_arrears >= 2:
                moved = self._transfer(credit.id, p.id, min(240, lendable), "loan-principal")
                if moved > 0:
                    repay = moved + max(10, int(moved * 0.078))
                    self.loans.append(Loan(self._next_loan_id, p.id, False, moved, repay, max(5, (repay + 59) // 60), 260, self.day))
                    self._next_loan_id += 1
                    self.loans_issued_total += 1
                    self.loans_month += 1
                    lendable -= moved
                    issued += 1

    def _pay_deposit_interest(self) -> None:
        credit = self.employers["ceres-credit"]
        total_dep = sum(p.deposit for p in self.people.values()) + sum(c.deposit for c in self.cohorts.values())
        if total_dep <= 0 or credit.cash < int(total_dep * 0.35):
            return
        pool = min(credit.cash // 20, int(total_dep * 0.012))
        if pool <= 0:
            return
        for c in self.cohorts.values():
            if c.deposit > 0:
                sh = (pool * c.deposit) // total_dep
                if sh > 0:
                    self._transfer(credit.id, c.account_id, sh, "deposit-interest")
        for p in self.people.values():
            if p.deposit > 0:
                sh = (pool * p.deposit) // total_dep
                if sh > 0:
                    self._transfer(credit.id, p.id, sh, "deposit-interest")

    def _run_imports(self) -> None:
        parts = self.goods["parts"]
        tp = max(int(120 * self.scale), int(parts.used_per_day * parts.target_days * 0.85))
        cp = max(int(180 * self.scale), int(parts.used_per_day * parts.target_days * 1.08))
        if parts.pending_import_qty == 0 and parts.stock < tp:
            imp = self.employers["repair-yard"] if self.employers["repair-yard"].cash >= parts.import_price * 20 else self.employers["occator-refinery"]
            qty = min(cp - parts.stock, int(220 * self.scale), imp.cash // max(1, parts.import_price))
            if qty > 0:
                self._transfer(imp.id, OFF_STATION, qty * parts.import_price, "import-parts")
                parts.pending_import_qty, parts.pending_import_day = qty, self.day + self.rng.randint(3, 6)

        food = self.goods["food"]
        tf = max(int(900 * self.scale), int(food.used_per_day * food.target_days * 0.85))
        cf = max(int(1200 * self.scale), int(food.used_per_day * food.target_days * 1.08))
        if food.pending_import_qty == 0 and food.stock < tf:
            imp = self.employers["ceres-vats"] if self.employers["ceres-vats"].status != "failed" else self.employers["port-office"]
            qty = min(cf - food.stock, int(2200 * self.scale), imp.cash // max(1, food.import_price))
            if qty > 0:
                self._transfer(imp.id, OFF_STATION, qty * food.import_price, "import-food")
                food.pending_import_qty, food.pending_import_day = qty, self.day + self.rng.randint(3, 6)

    def _run_labor_market(self) -> None:
        for e in self.employers.values():
            if e.status == "failed":
                continue
            est = max(1, e.staff * e.wage)
            runway = e.cash / est if e.staff > 0 else 999.0
            if e.cash < est:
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
                e.hours_cut = runway < 8.0
                e.status = "strained" if runway < 8.0 else "open"

        open_emps = [e for e in self.employers.values() if e.status == "open" and not e.hours_cut and e.staff < e.target_staff and e.cash > max(e.wage * 14, e.staff * e.wage * 10) and (self.day - e.last_layoff_day) >= 14]
        if open_emps:
            open_emps.sort(key=lambda e: e.wage, reverse=True)
            for p in self.people.values():
                if not p.seeking or p.doing == "away" or p.sick_days > 0 or p.training_days_left > 0:
                    continue
                chosen = open_emps[0]
                if chosen.staff < chosen.target_staff and not (chosen.id == p.last_layoff_emp and (self.day - p.last_layoff_day) < 21):
                    p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = chosen.id, chosen.wage, f"{chosen.name} staff", False, chosen.place
                    chosen.staff += 1
                    self.hires_month += 1

    def _lay_off_one(self, e: Employer) -> None:
        for p in self.people.values():
            if p.employer == e.id and not p.written and e.owner_id != p.id:
                p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = None, 0, None, True, None
                p.last_layoff_emp, p.last_layoff_day = e.id, self.day
                e.staff, e.last_layoff_day = max(0, e.staff - 1), self.day
                self.layoffs_month += 1
                self.layoffs_total += 1
                return

    def _fail_employer(self, e: Employer) -> None:
        e.status = "failed"
        for p in self.people.values():
            if p.employer == e.id:
                p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = None, 0, None, True, None
        for c in self.cohorts.values():
            if TRADE_TO_EMPLOYER.get(c.trade) == e.id:
                c.employed = 0
        e.staff = 0
        self.failures_month += 1
        self._emit("failure", e.place, [], [e.id], f"{e.name} closed after running out of operating cash.")

    def _update_prices(self) -> None:
        if self.day % 2 != 0:
            for g in self.goods.values():
                g.made_per_day = (g.made_per_day * 6 + g.made_today) // 7
                g.used_per_day = (g.used_per_day * 6 + g.used_today) // 7
            return
        for g in self.goods.values():
            g.made_per_day = (g.made_per_day * 6 + g.made_today) // 7
            g.used_per_day = (g.used_per_day * 6 + g.used_today) // 7
            ratio = g.stock / max(1, g.used_per_day * g.target_days)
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
                up = max(1, round(g.base_price * 0.08))
                dn = max(1, round(g.base_price * 0.06))
                if ratio < 0.45:
                    delta = up * 2
                elif ratio < 0.82:
                    delta = up
                elif ratio > 1.75:
                    delta = -dn * 2
                elif ratio > 1.28:
                    delta = -dn
            if delta != 0:
                g.price = max(1, g.price + delta)

    def _snapshot_month(self) -> None:
        totals = self._compute_totals()
        self.monthly_history.append({
            "month": self.day // 30, "day": self.day,
            "population": totals["population"], "employed": totals["employed"],
            "seeking": totals["seeking"], "median_savings": totals["median_savings"],
            "top_tenth_share": totals["top_tenth_share"],
            "money_on_station": totals["money_on_station"],
            "money_in": self.money_in_month, "money_out": self.money_out_month,
            "prices": {gid: g.price for gid, g in self.goods.items()},
            "shortages": dict(self.shortages_month), "failures": self.failures_month,
            "loans_issued": self.loans_month, "active_loans": totals["loans"],
            "defaults": self.defaults_month, "air_health": round(self.air_health, 1),
            "job_switches": self.job_switches_month, "hires": self.hires_month,
            "layoffs": self.layoffs_month, "illnesses": self.illness_month,
            "cpu_seconds": round(self._elapsed_cpu_so_far(), 3),
        })
        self.money_in_month = self.money_out_month = self.failures_month = 0
        self.loans_month = self.defaults_month = self.job_switches_month = 0
        self.hires_month = self.layoffs_month = self.illness_month = 0
        self.shortages_month = {}

    def _snapshot_year(self) -> None:
        tot = self._compute_totals()
        vt = self.shares.vote_tally()
        self.yearly_history.append({
            "year": self.day // 365, "day": self.day,
            "money_on_station": tot["money_on_station"],
            "employed_pct": round(100.0 * tot["employed"] / max(1, tot["population"]), 1),
            "median_savings": tot["median_savings"],
            "top_tenth_share": tot["top_tenth_share"],
            "air_health": tot["air_health"],
            "prices": {gid: g.price for gid, g in self.goods.items()},
            "shortage_days": {gid: g.shortage_days for gid, g in self.goods.items()},
            "usna_cash": self.employers["usna-finance"].cash,
            "power_cash": self.employers["ceres-power"].cash,
            "refinery_cash": self.employers["occator-refinery"].cash,
            "council_cash": self.employers["ceres-council"].cash,
            # In year 1 snapshot (day 365), report whether contract was active during the year ending today
            "water_contract_active": bool(self.water_contract and (self.water_contract.active or self.day == self.water_contract.end_day)),
            "votes": vt,
        })

    def _compute_totals(self) -> dict[str, Any]:
        employed = seeking = 0
        buckets: list[tuple[int, int]] = []
        for p in self.people.values():
            if p.employer is not None or p.doing == "away":
                employed += 1
            elif p.seeking:
                seeking += 1
            buckets.append((p.money + p.deposit, 1))
        for c in self.cohorts.values():
            if c.count <= 0:
                continue
            employed += c.employed
            seeking += max(0, c.count - c.employed)
            buckets.append(((c.money + c.deposit) // c.count, c.count))
        pop = len(self.people) + sum(c.count for c in self.cohorts.values())
        med, top = _weighted_median_and_top_share(buckets)
        return {
            "population": pop, "employed": employed, "seeking": seeking,
            "median_savings": med, "top_tenth_share": top,
            "money_on_station": self._total_internal_money(),
            "money_in": self.money_in, "money_out": self.money_out,
            "loans": len(self.loans), "defaults": self.defaults_total,
            "air_health": round(self.air_health, 1),
        }

    # ------------------------------------------------------------------
    # Public Read Views (exact boundary)
    # ------------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        now_dt = self.start_dt + timedelta(minutes=self.sim_minutes)
        minute_of_day = self.sim_minutes % MINUTES_PER_DAY
        dow = (self.start_dt.weekday() + (self.sim_minutes // MINUTES_PER_DAY)) % 7
        counts: dict[str, int] = {pid: 0 for pid in self.places}
        for c in self.cohorts.values():
            home = RING_HOME_PLACE[c.ring]
            if home in counts:
                counts[home] += c.count
        people_out: list[dict[str, Any]] = []
        for pid in self._people_order:
            p = self.people[pid]
            if p.to is not None and p.arrive_min is not None and self.sim_minutes >= p.arrive_min:
                cur_place, to_place, arr_iso = p.to, None, None
            else:
                cur_place, to_place = p.place, p.to
                arr_iso = _format_iso(self.start_dt + timedelta(minutes=p.arrive_min)) if p.arrive_min is not None else None
            if p.doing != "away" and cur_place in counts:
                counts[cur_place] += 1
            people_out.append({
                "id": p.id, "name": p.name, "place": cur_place, "to": to_place,
                "arrives": arr_iso, "doing": p.doing, "employer": p.employer,
            })
        return {
            "schema": 1, "time": _format_iso(now_dt), "seed": self.seed,
            "places": [{"id": pl.id, "name": pl.name, "ring": pl.ring, "kind": pl.kind,
                        "people": counts.get(pl.id, 0), "open": self._is_place_open(pl.id, minute_of_day, dow)}
                       for pl in self.places.values()],
            "people": people_out,
            "employers": [{"id": e.id, "name": e.name, "place": e.place, "staff": e.staff,
                           "openings": max(0, e.target_staff - e.staff) if e.status != "failed" else 0,
                           "wage": e.wage, "cash": e.cash, "status": e.status}
                          for e in self.employers.values()],
            "ships": [{"id": s.id, "name": s.name, "state": s.state,
                       "place": s.berth if s.state == "docked" else "space",
                       "departs": _format_iso(self.start_dt + timedelta(minutes=s.next_depart_min if s.state == "docked" else s.last_depart_min)),
                       "arrives": _format_iso(self.start_dt + timedelta(minutes=s.arrive_min)) if s.arrive_min is not None else None,
                       "crew": list(s.crew_ids) + list(s.hired_hand_ids)}
                      for s in self.ships.values()],
            "goods": [{"id": g.id, "name": g.name, "stock": g.stock, "unit": g.unit,
                       "price": g.price, "made_per_day": g.made_per_day, "used_per_day": g.used_per_day}
                      for g in self.goods.values()],
            "totals": self._compute_totals(),
            "cost": {"sim_minutes": self.sim_minutes, "cpu_seconds": round(self.cpu_seconds, 4),
                     "events": self.total_events, "state_bytes": self.estimate_state_bytes(), "model_calls": 0},
        }

    def person(self, person_id: str) -> dict[str, Any] | None:
        p = self.people.get(person_id)
        if p is None and person_id.startswith("grp:"):
            parts = person_id.split(":")
            if len(parts) >= 2:
                p = self.promote_from_cohort(parts[1], person_id)
        if p is None:
            return None
        active_loans = [{"id": ln.id, "remaining": ln.remaining, "daily_payment": ln.daily_payment, "missed_days": ln.missed_days}
                        for ln in self.loans if ln.borrower_id == p.id and ln.status == "active"]
        return {
            "id": p.id, "name": p.name, "age": p.age, "written": p.written,
            "home": p.home, "place": p.place, "to": p.to,
            "arrives": _format_iso(self.start_dt + timedelta(minutes=p.arrive_min)) if p.arrive_min is not None else None,
            "doing": p.doing, "employer": p.employer, "job_title": p.job_title,
            "wage": p.wage, "money": p.money, "deposit": p.deposit,
            "health": p.health, "sick_days": p.sick_days, "seeking": p.seeking,
            "ambition": p.ambition, "skills": dict(p.skills),
            "ties": [{"to": t[0], "kind": t[1], "trust": t[2]} for t in p.ties],
            "owns_bot": p.owns_bot, "bot_payments_left": p.bot_payments_left,
            "rent_arrears": p.rent_arrears, "credit_score": p.credit_score,
            "loans": active_loans,
            "recent_choices": [{"day": int(c[0]), "reason": str(c[1])} for c in p.choices],
        }

    def events_since(self, seq: int, limit: int = 200) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for ev in self.events:
            if ev["seq"] > seq:
                out.append(ev)
                if len(out) >= max(0, int(limit)):
                    break
        return out

    # ------------------------------------------------------------------
    # Serialization (exact lossless round-trip including shares & contract)
    # ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        ver, internal, gauss = self.rng.getstate()
        wc = self.water_contract
        return {
            "schema": 3, "seed": self.seed, "start_iso": _format_iso(self.start_dt),
            "rng_state": [ver, list(internal), gauss],
            "sim_minutes": self.sim_minutes, "day": self.day,
            "total_population": self.total_population, "scale": self.scale,
            "cpu_seconds": self.cpu_seconds, "group_cpu_seconds": self.group_cpu_seconds,
            "indiv_cpu_seconds": self.indiv_cpu_seconds,
            "event_seq": self.event_seq, "total_events": self.total_events, "events": list(self.events),
            "initial_money": self.initial_money, "money_in": self.money_in, "money_out": self.money_out,
            "money_in_month": self.money_in_month, "money_out_month": self.money_out_month,
            "water_export_rev_month": self.water_export_rev_month,
            "last_water_royalty_per_share": self.last_water_royalty_per_share,
            "usna_finance_start_share": self.usna_finance_start_share,
            "ledger_by_reason": self.ledger_by_reason, "belt_demand": self.belt_demand,
            "emergency_levy": self.emergency_levy, "emergency_levy_days": self.emergency_levy_days,
            "renew_water_contract": self.renew_water_contract,
            "pause_ice_exports_range": list(self.pause_ice_exports_range) if self.pause_ice_exports_range else None,
            "half_power_range": list(self.half_power_range) if self.half_power_range else None,
            "promoted_count": self.promoted_count, "air_health": self.air_health,
            "next_loan_id": self._next_loan_id, "defaults_total": self.defaults_total,
            "loans_issued_total": self.loans_issued_total, "shortages_month": self.shortages_month,
            "failures_month": self.failures_month, "defaults_month": self.defaults_month,
            "loans_month": self.loans_month, "job_switches_month": self.job_switches_month,
            "hires_month": self.hires_month, "layoffs_month": self.layoffs_month,
            "layoffs_total": self.layoffs_total, "illness_month": self.illness_month,
            "monthly_history": self.monthly_history, "yearly_history": self.yearly_history,
            "tracked_ids": self.tracked_ids, "tracked_logs": self.tracked_logs,
            "tracked_owner_draws": self.tracked_owner_draws,
            "shares": self.shares.to_dict(),
            "water_contract": [wc.id, wc.seller, wc.buyer, wc.yearly_quota, wc.fixed_price, wc.start_day,
                               wc.end_day, wc.called_this_year, wc.total_called, wc.active, wc.renewed, wc.year_index] if wc else None,
            "cohorts": [[c.id, c.ring, c.trade, c.age_band, c.means_band, c.shareholder,
                         c.count, c.employed, c.money, c.deposit, c.shares, c.serious,
                         c.proxied_shares, c.proxy_company, c.rent_per_day, c.wage_per_day]
                        for c in self.cohorts.values()],
            "goods": {gid: [g.id, g.name, g.unit, g.stock, g.price, g.base_price, g.target_days,
                            g.import_price, g.made_today, g.used_today, g.made_per_day,
                            g.used_per_day, g.shortage_days, g.shortage_today,
                            g.pending_import_qty, g.pending_import_day] for gid, g in self.goods.items()},
            "employers": {eid: [e.id, e.name, e.place, e.kind, e.skill_id, e.owner_id, e.cash, e.wage,
                                e.base_wage, e.target_staff, e.min_staff, e.staff, e.status,
                                e.unfilled_days, e.loss_days, e.revenue_today, e.payroll_today,
                                e.hours_cut, e.includes_meal, e.earth_owned_pct,
                                e.equipment_health, e.productivity_bonus, e.last_layoff_day, e.founded_day]
                          for eid, e in self.employers.items()},
            "ships": {sid: [s.id, s.name, s.kind, s.berth, s.yard, s.route, s.state, s.cycle_days,
                            s.voyage_days, s.dock_stay_days, s.next_depart_min, s.state_until_min,
                            s.last_depart_min, s.arrive_min, s.crew_ids, s.hired_hand_ids,
                            s.open_berth_pay, s.open_berth_role, s.open_berth_days,
                            s.cargo_water, s.voyages_done, s.delayed_days] for sid, s in self.ships.items()},
            "loans": [[ln.id, ln.borrower_id, ln.borrower_is_employer, ln.principal, ln.remaining,
                       ln.daily_payment, ln.rate_bps_month, ln.opened_day, ln.missed_days, ln.status]
                      for ln in self.loans],
            "people": [[p.id, p.name, p.age, p.written, p.home, p.place, p.to, p.depart_min,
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
                       for p in (self.people[pid] for pid in self._people_order)],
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
        rs = data["rng_state"]
        sim.rng.setstate((rs[0], tuple(rs[1]), rs[2]))
        for attr in (
            "sim_minutes", "day", "total_population", "scale", "cpu_seconds",
            "group_cpu_seconds", "indiv_cpu_seconds", "event_seq", "total_events",
            "initial_money", "money_in", "money_out", "money_in_month", "money_out_month",
            "water_export_rev_month", "last_water_royalty_per_share", "usna_finance_start_share",
            "belt_demand", "emergency_levy", "emergency_levy_days", "renew_water_contract",
            "promoted_count", "air_health", "defaults_total", "loans_issued_total",
            "failures_month", "defaults_month", "loans_month", "job_switches_month",
            "hires_month", "layoffs_month", "layoffs_total", "illness_month",
        ):
            setattr(sim, attr, data[attr])
        sim._next_loan_id = data["next_loan_id"]
        sim.pause_ice_exports_range = tuple(data["pause_ice_exports_range"]) if data["pause_ice_exports_range"] else None
        sim.half_power_range = tuple(data["half_power_range"]) if data["half_power_range"] else None
        sim.events = deque(data["events"], maxlen=EVENT_HISTORY_LIMIT)
        sim.ledger_by_reason = dict(data["ledger_by_reason"])
        sim.shortages_month = dict(data["shortages_month"])
        sim.monthly_history = list(data["monthly_history"])
        sim.yearly_history = list(data["yearly_history"])
        sim.tracked_ids = list(data["tracked_ids"])
        sim.tracked_logs = {k: list(v) for k, v in data["tracked_logs"].items()}
        sim.tracked_owner_draws = {k: int(v) for k, v in data["tracked_owner_draws"].items()}
        sim.shares = ShareRegistry.from_dict(data["shares"])
        sim.water_contract = WaterContract(*data["water_contract"]) if data["water_contract"] else None
        for pdef in content.places.values():
            sim.places[pdef.id] = Place(
                id=pdef.id, name=pdef.name, ring=pdef.ring, kind=pdef.kind,
                open_days=pdef.open_days, open_from=pdef.open_from, open_to=pdef.open_to,
                rent_per_day=RENT_BY_PLACE.get(pdef.id, 0),
            )
        sim.cohorts = {row[0]: Cohort(*row) for row in data["cohorts"]}
        sim.goods = {gid: Good(*vals) for gid, vals in data["goods"].items()}
        sim.employers = {eid: Employer(*vals) for eid, vals in data["employers"].items()}
        sim.ships = {sid: Ship(*vals) for sid, vals in data["ships"].items()}
        sim.loans = [Loan(*vals) for vals in data["loans"]]
        sim.people, sim._people_order = {}, []
        for row in data["people"]:
            p = Person(
                id=row[0], name=row[1], age=row[2], written=row[3], home=row[4],
                place=row[5], to=row[6], depart_min=row[7], arrive_min=row[8],
                doing=row[9], employer=row[10], money=row[11], deposit=row[12],
                skills=dict(row[13]), ties=[list(t) for t in row[14]],
                ambition=row[15], health=row[16], fed_today=row[17], seeking=row[18],
                job_title=row[19], wage=row[20], routine=Routine(*row[21]), ship_id=row[22],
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


def owners_or_empty(s: set[str]) -> set[str]:
    return s
