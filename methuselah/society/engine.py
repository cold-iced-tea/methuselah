"""Core deterministic simulation engine for the Ceres living station (2180).

Dynamic, unfrozen scale architecture (docs/history.md):
- ~1.5M starting residents carried as exact whole-number cohorts alongside
  full individual lives (default 5,000, always including the 29 written
  residents) sharing the same markets, wages, credit, and prices.
- Cohorts AND individuals experience births, aging, deaths, immigration,
  emigration, hiring, layoffs, trade switching, housing moves, borrowing,
  defaults, business births/buyouts/closures, and luxury/clinic spending.
- 60,000 numbered founding shares (1..60,000) via RLE `ShareRegistry`:
  1 vote + 1/60,000 water money, passing whole to 1 heir (whose seriousness
  can change across generations!), monthly duty clause, proxies driven by
  debt, distance, and boredom, rare sales from ruin.
- Named 2180 off-station water buyers (USNA fleet, Mars Transit, Belt outposts,
  Juno salvage fleets) with real price ceilings and refusals.
- 2151-2181 Water Agreement (first call on 109.5M t/yr at 18 scrip/t until
  14 August 2181 / day 365).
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
    RENT_BY_RING,
    RING_HOME_PLACE,
    TOTAL_POPULATION_DEFAULT,
    TRADE_TO_EMPLOYER,
    TRADE_TO_SKILL,
    Cohort,
    age_for_band,
    build_cohorts,
    cohort_key,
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
RING_LADDER = ("company-decks", "inner", "middle", "outer")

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

SKILL_TO_VENTURE = {
    "galley-craft": ("food", "Broth Stall", "wanjiru-counter", 40, True),
    "hull-and-seals": ("yard", "Seal Bench", "repair-yard", 54, False),
    "vacuum-operations": ("salvage", "Salvage Skiff", "berths-north", 50, False),
    "bot-maintenance": ("bots", "Bot Workshop", "old-company-decks-1", 50, False),
    "courier-craft": ("courier", "Courier Squad", "docks-concourse", 40, False),
    "brokerage-and-escrow": ("claims", "Broker Desk", "claims-exchange", 56, False),
}

RING_RANK = {
    "old-company-decks-1": 0,
    "old-company-decks-3": 0,
    "inner-rings-commons": 1,
    "middle-rings-plaza": 2,
    "outer-rings-terrace": 3,
}

# Named 2180 off-station water buyers (daily base demand in scale units, max price scrip/t)
WATER_BUYERS = (
    ("Mars Transit Depots", 68, 30),
    ("Vesta & Pallas Outposts", 58, 27),
    ("USNA Belt Tankers", 62, 31),
    ("Juno Salvage Fleets", 32, 33),
)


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
    return lo if val < lo else (hi if val > hi else val)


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
    """Deterministic Ceres living-station simulation (2180, dynamic ~1.5M)."""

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

        # Accounting (exact whole scrip)
        self.initial_money = 0
        self.money_in = 0
        self.money_out = 0
        self.ledger_by_reason: dict[str, int] = {}
        self.money_in_month = 0
        self.money_out_month = 0
        self.water_export_rev_month = 0
        self.last_water_royalty_per_share = 0
        self.usna_finance_start_share = 0.0

        # Dynamic population ledger
        self.total_population = TOTAL_POPULATION_DEFAULT
        self.expected_population = TOTAL_POPULATION_DEFAULT
        self.births_total = 0
        self.deaths_total = 0
        self.arrivals_total = 0
        self.departures_total = 0
        self.scale = 1.0
        self.belt_demand = 1.0
        self.emergency_levy = False
        self.emergency_levy_days = 0
        self.renew_water_contract = False
        self.buyer_refusals_total = 0
        self.cohort_loan_balance = 0  # aggregate real loans held by ceres-credit on cohorts
        self.cohort_loans_active = 0
        self.cohort_defaults_total = 0
        self.remote_share_holders = 0  # heirs who emigrated with shares (distance proxy driver)

        # Optional shock windows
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
        self.ventures_founded_total = 0
        self.buyouts_total = 0
        self.next_venture_id = 1
        self.monthly_history: list[dict[str, Any]] = []
        self.yearly_history: list[dict[str, Any]] = []
        self.tracked_ids: list[str] = []
        self.tracked_logs: dict[str, list[str]] = {}
        self.tracked_owner_draws: dict[str, int] = {}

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
        sim = cls(seed=seed, start_iso=start, content=load_content())
        indiv_count = max(29, int(residents))
        sim.total_population = max(indiv_count, int(total_population))
        sim.expected_population = sim.total_population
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
            "water": Good("water", "Water & Propellant", "t", int(5400 * s), 25, 25, 10, 38, int(520 * s), int(510 * s)),
            "food": Good("food", "Food & Vat Protein", "meal", int(11200 * s), 6, 6, 11, 9, int(840 * s), int(980 * s)),
            "parts": Good("parts", "Parts & Spares", "unit", int(600 * s), 40, 40, 10, 58, int(42 * s), int(48 * s)),
            "power": Good("power", "Power", "MWh", int(2450 * s), 10, 10, 4, 28, int(580 * s), int(580 * s)),
        }

        emp_specs = [
            ("occator-refinery", "Occator Ice Refinery", "tram-gate-occator", "refinery", "zero-g-rigging", None, int(42000 * s), 60, 0.11, 10, False),
            ("ceres-power", "Ceres Solar & Fusion Grid", "air-plant-annex", "power", "life-support", None, int(24000 * s), 56, 0.06, 5, False),
            ("ceres-vats", "Algae & Vat Cooperative", "inner-rings-commons", "vats", "galley-craft", None, int(26000 * s), 44, 0.14, 8, True),
            ("wanjiru-counter", "Wanjiru's Counter", "wanjiru-counter", "food", "galley-craft", "wanjiru-lindqvist", int(14000 * s), 38, 0.01, 4, True),
            ("ishaan-air-plant", "Air Plant & Scrubbers", "air-plant-annex", "air", "life-support", None, int(24000 * s), 54, 0.06, 6, False),
            ("ceres-council", "Ceres Council & Civic Works", "outer-rings-terrace", "council", "civic-records", None, int(48000 * s), 56, 0.05, 3, False),
            ("civic-registry", "Civic Registry", "civic-registry", "registry", "civic-records", None, int(14000 * s), 52, 0.01, 2, False),
            ("repair-yard", "Solis Repair Yard", "repair-yard", "yard", "hull-and-seals", "petra-solis", int(28000 * s), 58, 0.10, 8, False),
            ("port-office", "Port Office & Berths", "port-office", "port", "manifest-and-ledger", None, int(24000 * s), 54, 0.07, 4, False),
            ("hiring-hall", "Okonkwo Hiring & Freight", "hiring-hall", "hiring", "cargo-handling", "chidi-okonkwo", int(20000 * s), 40, 0.12, 8, False),
            ("claims-exchange", "Claims Exchange", "claims-exchange", "claims", "brokerage-and-escrow", "farid-mensah", int(18000 * s), 58, 0.01, 3, False),
            ("clinic-spinning-ward", "Spinning Ward Clinic", "clinic-spinning-ward", "clinic", "spin-ward-care", None, int(20000 * s), 54, 0.05, 4, False),
            ("deck-housing", "Old Company Decks", "old-company-decks-3", "housing", "station-stewardship", None, int(26000 * s), 36, 0.01, 3, False),
            ("ring-housing", "Ring Housing Trust", "middle-rings-plaza", "housing", "station-stewardship", None, int(28000 * s), 44, 0.16, 3, False),
            ("emeka-bots", "Deck 1 Bot Rental Bay", "old-company-decks-1", "bots", "bot-maintenance", "emeka-sorensen", int(14000 * s), 52, 0.01, 2, False),
            ("amara-couriers", "Inter-Ring Couriers", "docks-concourse", "courier", "courier-craft", "amara-ndiaye", int(10000 * s), 40, 0.01, 2, False),
            ("salvage-second-thought", "Second Thought Salvage", "berths-north", "salvage", "vacuum-operations", "sanaa-haddad", int(12000 * s), 50, 0.004, 1, False),
            ("shipping-lines", "Belt Hauler Operations", "berths-north", "shipping", "zero-g-rigging", None, int(26000 * s), 48, 0.01, 3, False),
            ("ceres-credit", "Ceres Credit Union", "middle-rings-plaza", "credit", "manifest-and-ledger", None, int(22000 * s), 52, 0.005, 2, False),
            ("usna-finance", "USNA Belt Finance Corp", "port-office", "usna", "brokerage-and-escrow", None, int(10000 * s), 60, 0.002, 2, False),
        ]
        for (eid, name, place, kind, skill, owner, cash, wage, share, min_st, meal) in emp_specs:
            self.employers[eid] = Employer(
                id=eid, name=name, place=place, kind=kind, skill_id=skill, owner_id=owner,
                cash=cash, wage=wage, base_wage=wage,
                target_staff=max(min_st, int(round(self.total_population * share))),
                min_staff=min_st, includes_meal=meal, equipment_health=90 + self.rng.randint(0, 10),
            )

        ship_epoch_dt = _parse_iso(CONTENT_SHIP_EPOCH)
        for sdef in self.content.ships.values():
            offset_min = int((_parse_iso(sdef.next_departure) - ship_epoch_dt).total_seconds() // 60)
            dep_min = max(60, ((offset_min + 59) // 60) * 60)
            op = sdef.open_berths[0] if sdef.open_berths else None
            self.ships[sdef.id] = Ship(
                id=sdef.id, name=sdef.name, kind=sdef.kind, berth=sdef.berth, yard=sdef.yard,
                route=sdef.route, state="docked", cycle_days=sdef.cycle_days,
                voyage_days=sdef.voyage_days, dock_stay_days=sdef.dock_stay_days,
                next_depart_min=dep_min, state_until_min=dep_min,
                last_depart_min=dep_min - sdef.cycle_days * MINUTES_PER_DAY, arrive_min=None,
                crew_ids=[pid for _, pid in sdef.crew if pid], hired_hand_ids=[],
                open_berth_pay=op[1] if op else 0, open_berth_role=op[0] if op else None,
                open_berth_days=op[2] if op else sdef.voyage_days,
            )

        skill_ids = tuple(self.content.skills.keys())
        for rdef in self.content.residents:
            emp_id = WRITTEN_JOB_EMPLOYER.get(rdef.id)
            if emp_id not in self.employers:
                emp_id = None
            wf_h = _clamp(rdef.work_from // 60, 0, 22)
            wt_h = _clamp(max(wf_h + 4, rdef.work_to // 60), 1, 23)
            sf_h = _clamp(rdef.sleep_from // 60, 0, 23)
            st_h = _clamp(rdef.sleep_to // 60, 0, 23)
            smap = {sid: 520 + self.rng.randint(0, 180) for sid in rdef.skills}
            if emp_id:
                smap.setdefault(self.employers[emp_id].skill_id, 360 + self.rng.randint(0, 120))
            p = Person(
                id=rdef.id, name=rdef.name, age=rdef.age, written=True,
                home=rdef.home, place=rdef.home, to=None, depart_min=0, arrive_min=None,
                doing="sleep", employer=emp_id, money=rdef.money, deposit=0, skills=smap,
                ties=[[to, kind, trust] for to, kind, trust in rdef.relationships],
                ambition=WRITTEN_AMBITIONS.get(rdef.id, "steady-living"),
                health=90 + self.rng.randint(0, 10), fed_today=0, seeking=(emp_id is None),
                job_title=rdef.job_title,
                wage=rdef.job_pay if rdef.job_pay > 0 else (self.employers[emp_id].wage if emp_id else 0),
                routine=Routine(
                    days_mask=0b0111111 if rdef.tier == "named" else 0b0011111,
                    work_start_hour=wf_h, work_end_hour=wt_h, sleep_start_hour=sf_h, sleep_end_hour=st_h,
                    work_place=rdef.job_place or (self.employers[emp_id].place if emp_id else None),
                    home_place=rdef.home,
                ),
                bot_payments_left=9 if rdef.id == "emeka-sorensen" else 0,
                goal_peak_savings=rdef.money,
            )
            self.people[p.id] = p
            self._people_order.append(p.id)
            if emp_id:
                self.employers[emp_id].staff += 1

        home_choices = (("old-company-decks-3", 30), ("old-company-decks-1", 18), ("inner-rings-commons", 26), ("middle-rings-plaza", 18), ("outer-rings-terrace", 8))
        emp_list = list(self.employers.values())
        for idx in range(len(self.content.residents), indiv_count):
            pid = f"res-{idx:04d}"
            roll, acc, home = self.rng.randrange(100), 0, "old-company-decks-3"
            for hid, wt in home_choices:
                acc += wt
                if roll < acc:
                    home = hid
                    break
            money = (self.rng.randint(1800, 5600) if home == "outer-rings-terrace"
                     else self.rng.randint(550, 2000) if home == "middle-rings-plaza"
                     else self.rng.randint(240, 1000) if home == "inner-rings-commons"
                     else self.rng.randint(80, 480))
            smap = {self.rng.choice(skill_ids): self.rng.randint(180, 620) for _ in range(1 if self.rng.random() < 0.6 else 2)}
            emp_id, wage, job_title, wp = None, 0, None, None
            if self.rng.random() < 0.90:
                ch = self.rng.choice(emp_list)
                emp_id, wage, job_title, wp = ch.id, ch.wage, f"{ch.name} staff", ch.place
                ch.staff += 1
                smap.setdefault(ch.skill_id, self.rng.randint(120, 320))
            wf_h = self.rng.choice((6, 7, 8, 9, 13))
            ties = [[self.rng.choice(self._people_order), "neighbor", self.rng.randint(8, 40)] for _ in range(2 if self._people_order else 0)]
            p = Person(
                id=pid, name=generate_name(self.rng), age=generate_age(self.rng), written=False,
                home=home, place=home, to=None, depart_min=0, arrive_min=None, doing="sleep",
                employer=emp_id, money=money, deposit=0, skills=smap, ties=ties,
                ambition=generate_ambition(self.rng), health=82 + self.rng.randint(0, 18),
                fed_today=0, seeking=(emp_id is None), job_title=job_title, wage=wage,
                routine=Routine(0b0111111 if home.startswith("old-company") else 0b0011111, wf_h, wf_h + 8, (wf_h - 9) % 24, (wf_h - 1) % 24, wp, home),
                goal_peak_savings=money,
            )
            self.people[pid] = p
            self._people_order.append(pid)

        self.cohorts = build_cohorts(self.total_population - len(self.people), TOTAL_SHARES, self.rng)
        for c in self.cohorts.values():
            eid = TRADE_TO_EMPLOYER.get(c.trade)
            if eid and eid in self.employers:
                self.employers[eid].staff += c.employed

        cohort_emps = {TRADE_TO_EMPLOYER.get(c.trade) for c in self.cohorts.values() if c.employed > 0}
        for e in self.employers.values():
            if e.id not in cohort_emps:
                e.target_staff = max(e.min_staff, e.staff)
            elif e.staff > e.target_staff:
                e.target_staff = e.staff

        self.shares = ShareRegistry.from_cohorts(self.cohorts, TOTAL_SHARES)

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

        usna = self.employers["usna-finance"]
        local_fin = credit.cash
        usna.cash = (local_fin * 30) // 70
        self.usna_finance_start_share = round(usna.cash / max(1, local_fin + usna.cash), 4)

        self.water_contract = WaterContract(
            id="water-agreement-2151", seller="occator-refinery", buyer="usna-finance",
            yearly_quota=int(100 * s) * 365, fixed_price=18, start_day=0, end_day=365,
        )
        self.initial_money = self._total_internal_money()
        self._pick_tracked_residents()
        self._emit("opening", "docks-concourse", [], [],
                   f"Ceres opens on 2180-08-14 with {self.total_population:,} residents, {TOTAL_SHARES:,} founding shares, and {100*self.usna_finance_start_share:.1f}% USNA finance.")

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
    # Cohort helpers (ensure destination cohort exists for mobility)
    # ------------------------------------------------------------------
    def _ensure_cohort(self, ring: str, trade: str, age_band: str, means_band: str, shareholder: bool, serious: bool = False) -> Cohort:
        cid = cohort_key(ring, trade, age_band, means_band, shareholder)
        c = self.cohorts.get(cid)
        if c is None:
            wmap = {"refinery": 56, "power": 54, "air": 54, "food": 42, "repair": 56, "port": 52, "hiring": 40, "civic": 54, "clinic": 54, "services": 44, "unemployed": 0}
            c = Cohort(
                id=cid, ring=ring, trade=trade, age_band=age_band, means_band=means_band,
                shareholder=shareholder, count=0, employed=0, money=0, deposit=0, shares=0,
                serious=serious, rent_per_day=RENT_BY_RING[ring], wage_per_day=wmap[trade],
            )
            self.cohorts[cid] = c
        return c

    def _move_cohort_people(
        self, src: Cohort, dst: Cohort, qty: int, transfer_shares: bool = False, flip_serious_rate: float = 0.0
    ) -> int:
        """Atomically move `qty` people + proportional money/deposit/shares from `src` to `dst`."""
        n = min(qty, src.count)
        if n <= 0 or src.id == dst.id:
            return 0
        cash = (src.money * n) // src.count
        dep = (src.deposit * n) // src.count
        emp_mv = min(src.employed, (src.employed * n) // src.count)
        sh_mv = 0
        if transfer_shares and src.shares > 0:
            want_sh = min(src.shares, (src.shares * n + src.count - 1) // src.count)
            if want_sh > 0:
                if flip_serious_rate > 0.0:
                    flip_cnt = max(0, int(want_sh * flip_serious_rate))
                    keep_cnt = want_sh - flip_cnt
                    if keep_cnt > 0:
                        sh_mv += self.shares.transfer_some(src.account_id, dst.account_id, keep_cnt, clear_proxy=False, new_serious=src.serious)
                    if flip_cnt > 0:
                        flipped = self.shares.transfer_some(src.account_id, dst.account_id, flip_cnt, clear_proxy=False, new_serious=not src.serious)
                        if src.serious:
                            self.shares.heirs_drifted_out += flipped
                        else:
                            self.shares.heirs_stepped_up += flipped
                        sh_mv += flipped
                else:
                    sh_mv = self.shares.transfer_some(src.account_id, dst.account_id, want_sh, clear_proxy=False, new_serious=src.serious)
                src.shares -= sh_mv
                dst.shares += sh_mv

        src.count -= n
        src.money -= cash
        src.deposit -= dep
        src.employed -= emp_mv
        dst.count += n
        dst.money += cash
        dst.deposit += dep
        if dst.trade != "unemployed":
            dst.employed += n
        return n

    # ------------------------------------------------------------------
    # Accounting (EXACT whole scrip conservation)
    # ------------------------------------------------------------------
    def _total_internal_money(self) -> int:
        return sum(p.money for p in self.people.values()) + sum(c.money for c in self.cohorts.values()) + sum(e.cash for e in self.employers.values())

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
            if payee in self.employers and reason not in ("deposit", "loan-repayment", "council-budget", "water-royalty-proxy", "usna-equity-dividend", "business-investment"):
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
        if live_pop != self.expected_population:
            raise AssertionError(f"Population mismatch: live={live_pop} expected={self.expected_population}")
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
                raise AssertionError(f"Invalid cohort: {c.id} cnt={c.count} m={c.money} d={c.deposit} sh={c.shares}")
        for e in self.employers.values():
            if e.cash < 0:
                raise AssertionError(f"Negative employer cash: {e.id}={e.cash}")
        for g in self.goods.values():
            if g.stock < 0:
                raise AssertionError(f"Negative stock: {g.id}={g.stock}")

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

    def promote_from_cohort(self, cohort_id: str, person_id: str) -> Person | None:
        if person_id in self.people:
            return self.people[person_id]
        c = self.cohorts.get(cohort_id)
        if c is None or c.count <= 0:
            return None
        cash, dep = c.money // c.count, c.deposit // c.count
        emp_take = 1 if c.employed > 0 and (c.employed >= c.count or c.trade != "unemployed") else 0
        c.count -= 1
        c.money -= cash
        c.deposit -= dep
        if emp_take:
            c.employed -= 1
        cert = None
        if c.shares > 0:
            cert = self.shares.split_out_one(c.account_id, person_id)
            if cert is not None:
                c.shares -= 1
        home = RING_HOME_PLACE[c.ring]
        eid = TRADE_TO_EMPLOYER.get(c.trade) if emp_take else None
        eid = eid if eid in self.employers else None
        p = Person(
            id=person_id, name=generate_name(self.rng), age=age_for_band(c.age_band, self.rng),
            written=False, home=home, place=home, to=None, depart_min=0, arrive_min=None,
            doing="sleep", employer=eid, money=cash, deposit=dep,
            skills={TRADE_TO_SKILL[c.trade]: 340 if eid else 180}, ties=[], ambition=generate_ambition(self.rng),
            health=88, fed_today=0, seeking=(eid is None),
            job_title=f"{self.employers[eid].name} staff" if eid else None,
            wage=self.employers[eid].wage if eid else 0,
            routine=Routine(0b0111111 if c.ring == "company-decks" else 0b0011111, 8, 16, 23, 7, self.employers[eid].place if eid else None, home),
            goal_peak_savings=cash + dep,
        )
        self.people[person_id] = p
        self._people_order.append(person_id)
        self.promoted_count += 1
        self._note_choice(p, f"Entered full tracking from {c.id}" + (f" with founding share #{cert}." if cert else "."))
        return p

    # ------------------------------------------------------------------
    # Time Advancement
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
        return True if not pl else (bool(pl.open_days & (1 << dow)) and pl.open_from <= minute_of_day < pl.open_to)

    def _tick_people_positions(self, total_min: int, hour: int, dow: int) -> None:
        travel = self.content.travel_minutes
        food_price = self.goods["food"].price
        for p in self.people.values():
            if p.to is not None and p.arrive_min is not None and total_min >= p.arrive_min:
                p.place, p.to, p.arrive_min = p.to, None, None
            if p.doing == "away":
                continue
            if p.sick_days > 0:
                dp, dd = ("clinic-spinning-ward" if p.health < 55 else p.home), "sick"
            elif p.training_days_left > 0:
                eid = SKILL_EMPLOYER.get(p.training_skill or "", "hiring-hall")
                dp, dd = (self.employers[eid].place if eid in self.employers else "hiring-hall"), "train"
            else:
                r = p.routine
                s0, s1 = r.sleep_start_hour, r.sleep_end_hour
                in_sleep = (s0 <= hour < s1) if s0 < s1 else (hour >= s0 or hour < s1)
                if in_sleep:
                    dp, dd = r.home_place, "sleep"
                elif bool(r.days_mask & (1 << dow)) and p.employer is not None and (r.work_start_hour <= hour < r.work_end_hour) and r.work_place:
                    dp, dd = r.work_place, "work"
                elif hour in (12, 18) and p.money >= food_price:
                    dp, dd = "wanjiru-counter", "leisure"
                elif p.seeking and 9 <= hour <= 12:
                    dp, dd = "hiring-hall", "leisure"
                else:
                    dp, dd = (r.home_place if hour >= 20 or hour < 7 else "docks-concourse"), "leisure"
            if p.to is None and p.place != dp:
                p.to, p.depart_min, p.arrive_min, p.doing = dp, total_min, total_min + max(1, travel.get(p.place, {}).get(dp, 8)), "travel"
            elif p.to is None:
                p.doing = dd

    # ------------------------------------------------------------------
    # Ships
    # ------------------------------------------------------------------
    def _tick_ships(self, total_min: int) -> None:
        for sh in self.ships.values():
            if sh.state == "docked" and total_min >= sh.next_depart_min:
                d = self._check_ship_delay(sh, False)
                if d > 0 and sh.delayed_days < 21:
                    sh.next_depart_min = sh.state_until_min = total_min + d * MINUTES_PER_DAY
                    sh.delayed_days += d
                else:
                    sh.delayed_days = 0
                    self._depart_ship(sh, total_min)
            elif sh.state == "outbound" and total_min >= sh.state_until_min:
                sh.state, sh.state_until_min = "away", sh.arrive_min - MINUTES_PER_DAY
            elif sh.state == "away" and total_min >= sh.state_until_min:
                d = self._check_ship_delay(sh, True)
                if d > 0:
                    sh.arrive_min += d * MINUTES_PER_DAY
                    sh.delayed_days += d
                    sh.state_until_min = sh.arrive_min - MINUTES_PER_DAY
                else:
                    sh.state, sh.state_until_min = "inbound", sh.arrive_min
            elif sh.state == "inbound" and total_min >= sh.state_until_min:
                self._arrive_ship(sh, total_min)

    def _check_ship_delay(self, sh: Ship, inbound: bool) -> int:
        yard = self.employers["repair-yard"]
        risk = (0.12 if inbound else 0.14) + (0.20 if (yard.status != "open" or yard.equipment_health < 70) else 0.0)
        if self.goods["parts"].stock < int(self.goods["parts"].used_per_day * 4):
            risk += 0.18
        return self.rng.randint(3, 10) if self.rng.random() < risk else 0

    def _depart_ship(self, sh: Ship, total_min: int) -> None:
        if sh.open_berth_pay > 0 and not sh.hired_hand_ids:
            cand = next((p for p in self.people.values() if p.doing != "away" and p.sick_days == 0 and p.training_days_left == 0 and p.id not in sh.crew_ids and (p.ambition == "save-for-berth" or p.seeking)), None)
            if cand:
                if cand.employer:
                    self.employers[cand.employer].staff = max(0, self.employers[cand.employer].staff - 1)
                    cand.employer, cand.wage, cand.job_title, cand.routine.work_place = None, 0, None, None
                cand.doing, cand.ship_id, cand.seeking, cand.to, cand.arrive_min = "away", sh.id, False, None, None
                sh.hired_hand_ids.append(cand.id)
                self._note_choice(cand, f"Signed onto {sh.name} for {sh.open_berth_pay} scrip on return.")
        for cid in sh.crew_ids:
            p = self.people.get(cid)
            if p and p.doing != "away":
                p.doing, p.ship_id, p.to, p.arrive_min = "away", sh.id, None, None
        w = self.goods["water"]
        sh.cargo_water = 0
        if not self._is_ice_export_paused() and w.stock > int(w.used_per_day * 7):
            cap = int(95 * self.scale) if sh.kind == "scheduled" else int(35 * self.scale)
            sh.cargo_water = self._consume_good("water", min(cap, w.stock - int(w.used_per_day * 7)))
        sh.state, sh.last_depart_min = "outbound", total_min
        sh.arrive_min = total_min + max(3, sh.voyage_days) * MINUTES_PER_DAY
        sh.state_until_min = total_min + MINUTES_PER_DAY
        self._emit("ship", sh.berth, sh.crew_ids + sh.hired_hand_ids, [], f"{sh.name} sailed on a {sh.voyage_days}-day run carrying {sh.cargo_water:,} t water.")

    def _arrive_ship(self, sh: Ship, total_min: int) -> None:
        sh.state, sh.voyages_done, sh.arrive_min, sh.delayed_days = "docked", sh.voyages_done + 1, None, 0
        sh.next_depart_min = sh.state_until_min = total_min + sh.dock_stay_days * MINUTES_PER_DAY
        if sh.cargo_water > 0:
            got = self._transfer(OFF_STATION, "occator-refinery", sh.cargo_water * max(18, int(round(self.goods["water"].base_price * self.belt_demand))), "water-export")
            self.water_export_rev_month += got
            sh.cargo_water = 0
        emp = self.employers["salvage-second-thought" if sh.id == "second-thought" else "shipping-lines"]
        if sh.id == "second-thought":
            sp = int(14 * self.scale) + self.rng.randint(2, 12)
            self._produce_good("parts", sp)
            self._transfer(OFF_STATION, emp.id, int(2400 * self.scale * self.belt_demand), "salvage")
            self._emit("salvage", sh.berth, list(sh.crew_ids), [emp.id], f"{sh.name} returned with {sp:,} salvaged parts.")
        else:
            self._transfer(OFF_STATION, emp.id, int((1600 if sh.kind == "scheduled" else 1350) * self.scale * self.belt_demand), "freight")
            self._transfer(OFF_STATION, "port-office", int(260 * self.scale), "berth-fee")
        for cid in sh.crew_ids:
            p = self.people.get(cid)
            if p:
                p.ship_id, p.doing, p.place = None, "leisure", sh.berth
        hands = list(sh.hired_hand_ids)
        sh.hired_hand_ids = []
        for cid in hands:
            p = self.people.get(cid)
            if not p:
                continue
            p.ship_id, p.doing, p.place, p.seeking = None, "leisure", sh.berth, True
            paid = self._transfer(emp.id, p.id, sh.open_berth_pay, "voyage-pay")
            if paid < sh.open_berth_pay and sh.id != "patient-margin":
                paid += self._transfer(OFF_STATION, p.id, sh.open_berth_pay - paid, "voyage-pay")
            self._note_choice(p, f"Collected {paid} scrip voyage pay from {sh.name}.")

    def _is_ice_export_paused(self) -> bool:
        return self.pause_ice_exports_range is not None and self.pause_ice_exports_range[0] <= self.day < self.pause_ice_exports_range[1]

    def _is_half_power(self) -> bool:
        return self.half_power_range is not None and self.half_power_range[0] <= self.day < self.half_power_range[1]

    # ------------------------------------------------------------------
    # Daily Economy Tick
    # ------------------------------------------------------------------
    def _tick_day(self, dow: int) -> None:
        wc = self.water_contract
        if wc is not None and wc.active and self.day >= wc.end_day:
            if self.renew_water_contract:
                wc.end_day += 365 * 30
                wc.renewed, wc.called_this_year = True, 0
                self._emit("contract", "port-office", [], ["occator-refinery", "usna-finance"],
                           "The 2151 water agreement was renewed for 30 years at 18 scrip/t.")
            else:
                wc.active = False
                self._emit("contract", "port-office", [], ["occator-refinery", "usna-finance"],
                           "The 2151 water agreement expired on 2181-08-14; American tankers now bid on open market.")
        elif wc is not None and wc.active and self.day > 0 and (self.day % 365 == 0):
            wc.called_this_year = 0
            wc.year_index += 1

        seasonal = 1.0 + 0.16 * math.sin(2.0 * math.pi * self.day / 180.0)
        self.belt_demand = max(0.60, min(1.42, 0.84 * self.belt_demand + 0.16 * seasonal + self.rng.uniform(-0.045, 0.045)))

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
            self._run_monthly_demographics()
            self._run_monthly_cohort_life()
            self._run_monthly_credit_cohorts()
            self._run_monthly_business_dynamics()
            self._run_monthly_shares_and_proxies()
            self._run_capital_reinvestment()
            self._distribute_owner_profits()
            self._pay_deposit_interest()

        if self.day % 365 == 0:
            self._run_yearly_aging_and_inheritance()

    # ------------------------------------------------------------------
    # Demographics: Births, Ageing, Deaths, Arrivals & Departures
    # ------------------------------------------------------------------
    def _run_monthly_demographics(self) -> None:
        tot_pop = len(self.people) + sum(c.count for c in self.cohorts.values())
        emp_cnt = sum(1 for p in self.people.values() if p.employer is not None or p.doing == "away") + sum(c.employed for c in self.cohorts.values())
        emp_pct = emp_cnt / max(1, tot_pop)
        food_p = self.goods["food"].price
        avg_wage = sum(e.wage for e in self.employers.values() if e.status != "failed") // max(1, sum(1 for e in self.employers.values() if e.status != "failed"))
        net_margin = avg_wage - (18 + 2 * food_p)

        # 1. Births (~1.5%/yr across young+mid cohorts -> added to young|unemployed|poor|0)
        young_mid = sum(c.count for c in self.cohorts.values() if c.age_band in ("young", "mid"))
        births = int(young_mid * 0.00125)
        if births > 0:
            nursery = self._ensure_cohort("company-decks", "unemployed", "young", "poor", False)
            nursery.count += births
            self.expected_population += births
            self.births_total += births

        # 2. Natural deaths (~0.06%/mo young, ~0.25%/mo mid, ~1.2%/mo old; worse if bad air)
        air_stress = 1.0 + max(0.0, (82.0 - self.air_health) * 0.04)
        young_sh = [c for c in self.cohorts.values() if c.shareholder and c.age_band == "young" and c.count > 0]
        y_idx = 0
        month_deaths = 0
        for c in list(self.cohorts.values()):
            if c.count < 50:
                continue
            rate = (0.00025 if c.age_band == "young" else 0.0009 if c.age_band == "mid" else 0.0045) * air_stress
            died = int(c.count * rate)
            if died <= 0:
                continue
            # Money & deposits stay with the family cohort (estate passed to family)
            emp_d = min(c.employed, (c.employed * died) // c.count)
            c.count -= died
            c.employed -= emp_d
            self.expected_population -= died
            self.deaths_total += died
            month_deaths += died
            if c.shares > 0 and young_sh:
                # Inherit shares whole to one younger heir (seriousness can drift!)
                pass_sh = min(c.shares, (c.shares * died) // (c.count + died))
                if pass_sh > 0:
                    heir = young_sh[y_idx % len(young_sh)]
                    y_idx += 1
                    flip = int(pass_sh * (0.20 if c.serious else 0.14))
                    keep = pass_sh - flip
                    moved = 0
                    if keep > 0:
                        moved += self.shares.transfer_some(c.account_id, heir.account_id, keep, clear_proxy=False, new_serious=c.serious)
                    if flip > 0:
                        fm = self.shares.transfer_some(c.account_id, heir.account_id, flip, clear_proxy=False, new_serious=not c.serious)
                        if c.serious:
                            self.shares.heirs_drifted_out += fm
                        else:
                            self.shares.heirs_stepped_up += fm
                        moved += fm
                    c.shares -= moved
                    heir.shares += moved
                    self.shares.inheritances += moved

        # 3. Arrivals (immigration) when Ceres pays well and air is breathable
        arrivals = 0
        if emp_pct > 0.87 and net_margin > 6 and self.air_health >= 85.0:
            arr_rate = min(0.0055, 0.0018 + (net_margin - 6) * 0.00018 + max(0.0, emp_pct - 0.90) * 0.025)
            arrivals = int(tot_pop * arr_rate)
            if arrivals > 0:
                dst = self._ensure_cohort("company-decks", "unemployed", "young", "poor", False)
                dst.count += arrivals
                self.expected_population += arrivals
                self.arrivals_total += arrivals
                self._transfer(OFF_STATION, dst.account_id, arrivals * 180, "arrival-cash")

        # 4. Departures (emigration) when poor, unemployed, low wages, or bad air
        departures = 0
        dep_base = 0.0012 + (0.0035 if self.air_health < 85.0 else 0.0) + (0.003 if emp_pct < 0.86 else 0.0)
        unemp_cohorts = [c for c in self.cohorts.values() if c.trade == "unemployed" and not c.shareholder and c.count > 200]
        for c in unemp_cohorts:
            leave = int(c.count * (dep_base + 0.004))
            if leave <= 0:
                continue
            take_cash = (c.money * leave) // c.count
            c.count -= leave
            self.expected_population -= leave
            self.departures_total += leave
            departures += leave
            if take_cash > 0:
                self._transfer(c.account_id, OFF_STATION, take_cash, "departure-cash")
        # Remote shareholder heirs: a tiny fraction leave Ceres while keeping certificates (distance -> proxy driver!)
        if self.air_health < 90.0 or net_margin < 10:
            self.remote_share_holders = min(8000, self.remote_share_holders + self.rng.randint(15, 65))
        elif self.remote_share_holders > 0 and self.rng.random() < 0.35:
            self.remote_share_holders = max(0, self.remote_share_holders - self.rng.randint(5, 25))

        if (arrivals > 6000 or departures > 5000) and (self.day % 90 == 0):
            self._emit("migration", "port-office", [], [],
                       f"{arrivals:,} newcomers arrived and {departures:,} left Ceres this month (employment {100*emp_pct:.1f}%, air {self.air_health:.0f}%).")

        # Sync staff counts on employers after mortality
        self._recount_staff()

    def _run_yearly_aging_and_inheritance(self) -> None:
        # 1. Age every individual (Tunde 19->29, Wanjiru 45->55 over 10 yrs!)
        died_ids: list[str] = []
        for p in self.people.values():
            p.age += 1
            if p.age >= 64:
                risk = 0.015 if p.age < 72 else 0.055 if p.age < 82 else 0.14
                if self.rng.random() < risk:
                    died_ids.append(p.id)
        for pid in died_ids:
            p = self.people[pid]
            if p.employer:
                self.employers[p.employer].staff = max(0, self.employers[p.employer].staff - 1)
                p.employer = None
            heir = next((self.people[str(t[0])] for t in p.ties if str(t[0]) in self.people and str(t[0]) != pid), None)
            if heir:
                if p.money > 0:
                    self._transfer(pid, heir.id, p.money, "inheritance")
                heir.deposit += p.deposit
                p.deposit = 0
                self._note_choice(heir, f"Inherited estate from {p.name}.")
            else:
                fam = self._ensure_cohort("middle", "services", "young", "comfortable", False)
                if p.money > 0:
                    self._transfer(pid, fam.account_id, p.money, "inheritance")
                fam.deposit += p.deposit
                p.deposit = 0
            self.shares.transfer_some(pid, heir.id if heir else "cohort:middle|services|young|comfortable|0", 10, clear_proxy=False)
            self._emit("death", p.home, [pid], [], f"{p.name} died at {p.age}; estate passed to {heir.name if heir else 'station heirs'}.")
            del self.people[pid]
            self._people_order.remove(pid)
            self.expected_population -= 1
            self.deaths_total += 1

        # 2. Age cohorts across bands (young -> mid -> old)
        for c in list(self.cohorts.values()):
            if c.count < 100 or c.age_band == "old":
                continue
            rate = 1.0 / 18.0 if c.age_band == "young" else 1.0 / 20.0
            n = int(c.count * rate)
            if n > 0:
                next_band = "mid" if c.age_band == "young" else "old"
                dst = self._ensure_cohort(c.ring, c.trade, next_band, c.means_band, c.shareholder, serious=c.serious)
                self._move_cohort_people(c, dst, n, transfer_shares=c.shareholder, flip_serious_rate=0.0)

        # 3. Generational seriousness drift among founding families
        for c in list(self.cohorts.values()):
            if not c.shareholder or c.shares < 10:
                continue
            if c.serious and (self.air_health >= 94.0 or self.rng.random() < 0.3):
                # Comfortable quiet years make some serious heirs lose interest
                drift = max(1, int(c.shares * self.rng.uniform(0.015, 0.045)))
                self.shares.flip_seriousness(c.account_id, drift, to_serious=False)
            elif (not c.serious) and (self.air_health < 90.0 or self.rng.random() < 0.25):
                # Crises or idealistic young heirs step back up
                step_rate = 0.06 if self.air_health < 90.0 else self.rng.uniform(0.01, 0.028)
                step = max(1, int(c.shares * step_rate))
                if self.shares.flip_seriousness(c.account_id, step, to_serious=True) > 0:
                    c.serious = False  # keep cohort tag; ShareRegistry holds exact split!

        self._recount_staff()

    def _recount_staff(self) -> None:
        counts: dict[str, int] = {eid: 0 for eid in self.employers}
        for p in self.people.values():
            if p.employer and p.employer in counts:
                counts[p.employer] += 1
        for c in self.cohorts.values():
            eid = TRADE_TO_EMPLOYER.get(c.trade)
            if eid and eid in counts:
                counts[eid] += c.employed
        for eid, cnt in counts.items():
            self.employers[eid].staff = cnt

    # ------------------------------------------------------------------
    # Cohort Labor, Trade Switching, Housing Mobility & Wealth Spending
    # ------------------------------------------------------------------
    def _run_monthly_cohort_life(self) -> None:
        # 1. Dynamic employer staffing targets & wages (unfreezes wages & jobs at full 1.5M scale!)
        for e in self.employers.values():
            if e.status == "failed":
                continue
            payroll = max(1, e.staff * e.wage)
            runway = e.cash / payroll if e.staff > 0 else 999.0
            if runway > 34 and e.kind in ("refinery", "yard", "vats", "port", "hiring", "clinic", "housing", "power"):
                e.target_staff = int(e.target_staff * 1.02) + 10
                if e.staff < e.target_staff:
                    bump = max(1, e.wage // 28)
                    e.wage += bump
                    if bump >= 2 and self.rng.random() < 0.45:
                        self._emit("wage", e.place, [], [e.id], f"{e.name} raised pay to {e.wage} scrip/day to attract workers.")
            elif runway < 12 and e.kind != "council":
                if e.target_staff > e.min_staff:
                    e.target_staff = max(e.min_staff, int(e.target_staff * 0.96))
                if e.wage > max(26, int(e.base_wage * 0.72)):
                    e.wage = max(26, e.wage - max(1, e.wage // 25))
            # Emergency air-plant wage bid during bad air
            if e.id == "ishaan-air-plant" and self.air_health < 90.0 and e.staff < e.target_staff and e.cash > payroll * 3:
                top_w = max(x.wage for x in self.employers.values() if x.status != "failed")
                if e.wage < top_w + 4:
                    e.wage = min(top_w + 4, e.wage + 4)
                    self._emit("wage", e.place, [], [e.id], f"Air Plant raised pay to {e.wage} scrip/day to keep scrubbers staffed.")

        # 2. Cohort hiring from unemployed into sectors with openings
        unemp = [c for c in self.cohorts.values() if c.trade == "unemployed" and c.count > 0]
        hiring_trades = []
        for trade, eid in TRADE_TO_EMPLOYER.items():
            if not eid or eid not in self.employers:
                continue
            e = self.employers[eid]
            if e.status == "open" and e.staff < e.target_staff and e.cash > e.staff * e.wage * 12:
                hiring_trades.append((e.wage, trade, e))
        hiring_trades.sort(key=lambda t: -t[0])
        for _, trade, e in hiring_trades:
            openings = e.target_staff - e.staff
            if openings <= 0:
                continue
            for uc in unemp:
                if openings <= 0:
                    break
                take = min(openings, int(uc.count * 0.25))
                if take > 0:
                    dst = self._ensure_cohort(uc.ring, trade, uc.age_band, uc.means_band, uc.shareholder, serious=uc.serious)
                    moved = self._move_cohort_people(uc, dst, take, transfer_shares=uc.shareholder)
                    e.staff += moved
                    openings -= moved
                    self.hires_month += moved

        # 3. Cohort layoffs at strained employers
        for trade, eid in TRADE_TO_EMPLOYER.items():
            if not eid or eid not in self.employers:
                continue
            e = self.employers[eid]
            if e.status != "failed" and e.staff > e.target_staff and e.cash < e.staff * e.wage * 10:
                excess = min(e.staff - e.target_staff, max(50, int(e.staff * 0.04)))
                for c in list(self.cohorts.values()):
                    if excess <= 0:
                        break
                    if c.trade == trade and c.employed > 0:
                        lay = min(excess, c.employed, c.count)
                        if lay > 0:
                            dst = self._ensure_cohort(c.ring, "unemployed", c.age_band, c.means_band, c.shareholder, serious=c.serious)
                            moved = self._move_cohort_people(c, dst, lay, transfer_shares=c.shareholder)
                            e.staff = max(0, e.staff - moved)
                            excess -= moved
                            self.layoffs_month += moved
                            self.layoffs_total += moved

        # 4. Cohort trade switching toward meaningfully higher-paying trades
        if len(hiring_trades) >= 2:
            best_w, best_tr, best_e = hiring_trades[0]
            if best_e.staff < best_e.target_staff:
                for c in list(self.cohorts.values()):
                    if c.trade in ("unemployed", best_tr) or c.count < 500 or best_e.staff >= best_e.target_staff:
                        continue
                    cur_eid = TRADE_TO_EMPLOYER.get(c.trade)
                    if cur_eid and cur_eid in self.employers and best_w >= int(self.employers[cur_eid].wage * 1.15):
                        sw = min(best_e.target_staff - best_e.staff, int(c.count * 0.03))
                        if sw > 0:
                            dst = self._ensure_cohort(c.ring, best_tr, c.age_band, c.means_band, c.shareholder, serious=c.serious)
                            moved = self._move_cohort_people(c, dst, sw, transfer_shares=c.shareholder)
                            self.employers[cur_eid].staff = max(0, self.employers[cur_eid].staff - moved)
                            best_e.staff += moved
                            self.job_switches_month += moved

        # 5. Cohort housing mobility (upgrade when flush, downgrade when broke)
        for c in list(self.cohorts.values()):
            if c.count < 200:
                continue
            pc = (c.money + c.deposit) // c.count
            r_idx = RING_LADDER.index(c.ring)
            if pc > 3500 and r_idx < 3:
                mv = max(1, int(c.count * 0.04))
                dst = self._ensure_cohort(RING_LADDER[r_idx + 1], c.trade, c.age_band, c.means_band, c.shareholder, serious=c.serious)
                self._move_cohort_people(c, dst, mv, transfer_shares=c.shareholder)
            elif pc < 90 and r_idx > 0:
                mv = max(1, int(c.count * 0.06))
                dst = self._ensure_cohort(RING_LADDER[r_idx - 1], c.trade, c.age_band, c.means_band, c.shareholder, serious=c.serious)
                self._move_cohort_people(c, dst, mv, transfer_shares=c.shareholder)

        # 6. Wealthy & Shareholder Spending (NO caps! Money actually circulates & exits to Earth clinics!)
        for c in self.cohorts.values():
            if c.count <= 0:
                continue
            pc = (c.money + c.deposit) // c.count
            if pc > 4000:
                # Pull surplus deposit back into spending cash if pocket is low
                if c.money < c.count * 1200 and c.deposit > 0 and self.employers["ceres-credit"].cash > 0:
                    pull = min(c.deposit // 4, c.count * 1800, self.employers["ceres-credit"].cash)
                    if pull > 0:
                        self._transfer("ceres-credit", c.account_id, pull, "deposit-withdrawal")
                        c.deposit -= pull
                # Spend on local services: dining/counter, bots, clinic care, couriers, housing upgrades
                if c.money > c.count * 1200:
                    spend = (c.money - c.count * 1000) // 10
                    self._transfer(c.account_id, "wanjiru-counter", (spend * 20) // 100, "luxury-local")
                    self._transfer(c.account_id, "emeka-bots", (spend * 20) // 100, "bot-purchase")
                    self._transfer(c.account_id, "clinic-spinning-ward", (spend * 20) // 100, "private-clinic")
                    self._transfer(c.account_id, "ring-housing", (spend * 15) // 100, "housing-upgrade")
                    # Rich patients travel for European/Earth long-life clinics & imported goods!
                    self._transfer(c.account_id, OFF_STATION, (spend * 25) // 100, "earth-clinic")

        self._recount_staff()

    def _run_monthly_credit_cohorts(self) -> None:
        """Put Ceres Credit Union's billions to work: real lending to cohorts, firms & defaults."""
        credit = self.employers["ceres-credit"]
        if credit.status == "failed":
            return
        total_dep = sum(p.deposit for p in self.people.values()) + sum(c.deposit for c in self.cohorts.values())

        # Service existing aggregate cohort loan pool
        if self.cohort_loan_balance > 0:
            borrowers = [c for c in self.cohorts.values() if c.count > 0 and c.money > 0 and (c.means_band in ("poor", "modest") or c.trade == "unemployed")]
            due = max(1, self.cohort_loan_balance // 14)
            paid_tot = 0
            if borrowers:
                share = due // len(borrowers)
                for c in borrowers:
                    paid_tot += self._transfer(c.account_id, credit.id, min(share, c.money // 5), "loan-repayment")
            self.cohort_loan_balance = max(0, self.cohort_loan_balance - paid_tot)
            # Defaults on unpaid portion when cohorts are squeezed
            if paid_tot < int(due * 0.65):
                short_frac = (due - paid_tot) / max(1, due)
                bad_debt = int(self.cohort_loan_balance * short_frac * 0.08)
                if bad_debt > 0:
                    self.cohort_loan_balance = max(0, self.cohort_loan_balance - bad_debt)
                    defs = max(1, bad_debt // 800)
                    self.cohort_defaults_total += defs
                    self.defaults_total += defs
                    self.defaults_month += defs

        # Issue real loans from Credit Union reserves toward a 65% loan-to-deposit ratio
        reserve_floor = int(total_dep * 0.25)
        lendable = max(0, credit.cash - reserve_floor)
        if lendable > int(50000 * self.scale):
            # A. Working-capital bridge loans to strained firms
            for e in self.employers.values():
                if e.id == credit.id or e.status == "failed":
                    continue
                need = e.staff * e.wage * 6
                if need > 0 and e.cash < e.staff * e.wage * 4 and lendable >= need:
                    moved = self._transfer(credit.id, e.id, need, "loan-principal")
                    if moved > 0:
                        self.cohort_loan_balance += moved
                        self.loans_issued_total += 1
                        self.loans_month += 1
                        lendable -= moved
                        self._emit("loan", e.place, [], [e.id, credit.id], f"Ceres Credit Union lent {moved:,} scrip to {e.name}.")
            # B. Real household & small-business loans to cohorts (stops 7.5B idle pile!)
            target_pool = int(lendable * 0.45)
            targets = [c for c in self.cohorts.values() if c.count > 0 and c.means_band in ("poor", "modest", "comfortable")]
            if targets and target_pool > 0:
                per_c = target_pool // len(targets)
                lent_now = 0
                for c in targets:
                    if per_c > 0:
                        moved = self._transfer(credit.id, c.account_id, per_c, "loan-principal")
                        lent_now += moved
                if lent_now > 0:
                    self.cohort_loan_balance += lent_now
                    est_cnt = max(1, lent_now // 2400)
                    self.cohort_loans_active = max(1, self.cohort_loan_balance // 2400)
                    self.loans_issued_total += est_cnt
                    self.loans_month += est_cnt

    def _run_monthly_business_dynamics(self) -> None:
        # 1. Buyout of failed/insolvent private enterprise
        for tgt in list(self.employers.values()):
            if tgt.kind in ("council", "registry", "air", "credit", "usna"):
                continue
            if tgt.status == "open" or (tgt.status == "strained" and tgt.loss_days < 8):
                continue
            work_cap = max(int(2000 * self.scale), tgt.min_staff * tgt.wage * 10)
            buyer = next((b for b in self.employers.values() if b.id != tgt.id and b.status == "open" and b.cash > work_cap * 4), None)
            if buyer:
                self._transfer(buyer.id, tgt.id, work_cap, "buyout-capital")
                tgt.status, tgt.loss_days, tgt.hours_cut, tgt.equipment_health = "open", 0, False, max(75, tgt.equipment_health)
                self.buyouts_total += 1
                self._emit("business", tgt.place, [], [buyer.id, tgt.id], f"{buyer.name} bought out {tgt.name} with {work_cap:,} scrip in fresh capital.")
                break

        # 2. New resident venture creation
        if sum(1 for e in self.employers.values() if e.founded_day > 0 and e.status != "failed") >= 8:
            return
        owned_open = {e.owner_id for e in self.employers.values() if e.owner_id and e.status != "failed"}
        for p in self.people.values():
            if p.id in owned_open or p.doing == "away" or p.sick_days > 0:
                continue
            if (p.money + p.deposit) < 2600:
                continue
            best_sid = next((sid for sid, lvl in p.skills.items() if sid in SKILL_TO_VENTURE and lvl >= 380), None)
            if not best_sid or self.rng.random() > 0.25:
                continue
            kind, suffix, place, wage, meal = SKILL_TO_VENTURE[best_sid]
            cap = 2200
            if p.money < cap and p.deposit > 0 and self.employers["ceres-credit"].cash > 0:
                pull = min(p.deposit, cap - p.money, self.employers["ceres-credit"].cash)
                self._transfer("ceres-credit", p.id, pull, "deposit-withdrawal")
                p.deposit -= pull
            if p.money < cap:
                continue
            vid = f"venture-{self.next_venture_id}"
            self.next_venture_id += 1
            vname = f"{p.name.split()[-1]} {suffix}"
            if p.employer:
                self.employers[p.employer].staff = max(0, self.employers[p.employer].staff - 1)
            self.employers[vid] = Employer(vid, vname, place, kind, best_sid, p.id, 0, wage, wage, 12, 1, 1, "open", includes_meal=meal, equipment_health=95, founded_day=self.day)
            self.owners[vid] = {f"person:{p.id}": 100}
            self._transfer(p.id, vid, cap, "business-investment")
            p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = vid, wage, f"Owner, {vname}", False, place
            self.ventures_founded_total += 1
            self._note_choice(p, f"Invested {cap:,} scrip to launch {vname}.")
            self._emit("business", place, [p.id], [vid], f"{p.name} opened {vname} with {cap:,} scrip in startup capital.")
            break

    # ------------------------------------------------------------------
    # Production, Named 2180 Water Buyers & Refusal
    # ------------------------------------------------------------------
    def _effective_staff(self, eid: str) -> float:
        e = self.employers[eid]
        return 0.0 if (e.status == "failed" or e.staff <= 0) else float(e.staff) * (0.75 if e.hours_cut else 1.0) * (0.55 + 0.45 * e.equipment_health / 100.0) * e.productivity_bonus

    def _tick_equipment_wear(self) -> None:
        if self.day % 7 != 1:
            return
        for e in self.employers.values():
            if e.status == "failed" or e.kind not in ("refinery", "power", "vats", "yard", "air", "bots", "clinic"):
                continue
            e.equipment_health = max(30, e.equipment_health - self.rng.randint(2, 5))
            if e.equipment_health < 72 and self.rng.random() < (75 - e.equipment_health) * 0.009:
                pn = max(2, int(round(4.0 * self.scale)))
                got = self._consume_good("parts", pn)
                if got > 0:
                    self._transfer(e.id, "repair-yard", got * self.goods["parts"].price, "parts-buy")
                if got >= pn:
                    e.equipment_health = min(96, e.equipment_health + 18)
                else:
                    e.equipment_health = max(22, e.equipment_health - 12)
                    self._emit("breakdown", e.place, [], [e.id], f"{e.name} broke down short of parts (health {e.equipment_health}%).")
            elif e.equipment_health < 84 and e.cash >= self.goods["parts"].price * max(1, int(round(2 * self.scale))):
                got = self._consume_good("parts", max(1, int(round(2 * self.scale))))
                if got > 0:
                    self._transfer(e.id, "repair-yard", got * self.goods["parts"].price, "parts-buy")
                    e.equipment_health = min(100, e.equipment_health + 10)

    def _deliver_pending_imports(self) -> None:
        for g in self.goods.values():
            if g.pending_import_qty > 0 and self.day >= g.pending_import_day:
                if self.rng.random() < 0.16:
                    g.pending_import_day += self.rng.randint(4, 10)
                else:
                    self._produce_good(g.id, g.pending_import_qty)
                    g.pending_import_qty, g.pending_import_day = 0, -1

    def _throttle_factor(self, gid: str, max_days: float) -> float:
        g = self.goods[gid]
        r = g.stock / max(1.0, g.used_per_day * max_days)
        return 0.15 if r >= 1.0 else (max(0.35, (1.0 - r) / 0.15) if r >= 0.85 else 1.0)

    def _run_production_and_trade(self) -> None:
        s = self.scale
        docked = sum(1 for sh in self.ships.values() if sh.state == "docked")
        demand_mult = self.belt_demand * (0.78 + 0.07 * docked)

        deck_res = sum(1 for p in self.people.values() if p.home.startswith("old-company"))
        ring_res = sum(1 for p in self.people.values() if p.home in ("inner-rings-commons", "middle-rings-plaza", "outer-rings-terrace"))
        for c in self.cohorts.values():
            if c.ring == "company-decks":
                deck_res += c.count
            else:
                ring_res += c.count

        # 1. Power grid (realistic ~1.25x margin + small load noise; halved during shock!)
        pwr_emp = self.employers["ceres-power"]
        if pwr_emp.status != "failed":
            power = self.goods["power"]
            max_cap = max(120, int(self._effective_staff("ceres-power") * 20))
            if self._is_half_power():
                max_cap = max(60, max_cap // 2)
            target_batt = max(int(800 * s), power.used_per_day * power.target_days)
            noise = self.rng.uniform(0.95, 1.05)
            desired = int(round((power.used_per_day * noise) + (target_batt - power.stock) / 2.2))
            dispatch = _clamp(desired, int(max_cap * 0.25), max_cap)
            parts_need = max(1, int(round(self._effective_staff("ceres-power") * 0.08 * max(0.5, dispatch / max(1, max_cap)))))
            pg = self._consume_good("parts", parts_need)
            if pg > 0:
                self._transfer(pwr_emp.id, "repair-yard", pg * self.goods["parts"].price, "parts-buy")
            self._produce_good("power", int(round(dispatch * (0.72 + 0.28 * (pg / parts_need)))))

        # 2. Parts fabrication
        yard = self.employers["repair-yard"]
        if yard.status != "failed":
            st_full = self._effective_staff("repair-yard")
            st = st_full * max(0.35, self._throttle_factor("parts", 12.2) if self.goods["parts"].price <= self.goods["parts"].base_price else 1.0)
            pn = max(1, int(st * 1.15))
            pg = self._consume_good("power", pn)
            if pg > 0:
                self._transfer(yard.id, "ceres-power", pg * self.goods["power"].price, "power-bill")
            self._produce_good("parts", int(round(st * 0.78 * (0.60 + 0.40 * (pg / pn)))))
            self._transfer(OFF_STATION, yard.id, int(st_full * 42 * demand_mult), "ship-repair")

        # 3. Water & Propellant + Water Agreement + Named 2180 Belt Buyers with Refusal!
        ref = self.employers["occator-refinery"]
        if ref.status != "failed":
            st_full = self._effective_staff("occator-refinery")
            st = st_full * max(0.35, self._throttle_factor("water", 12.5) if self.goods["water"].price <= self.goods["water"].base_price else 1.0)
            pw_n, pt_n = max(1, int(st * 1.7)), max(1, int(round(st * 0.18)))
            pw_g, pt_g = self._consume_good("power", pw_n), self._consume_good("parts", pt_n)
            if pw_g > 0:
                self._transfer(ref.id, "ceres-power", pw_g * self.goods["power"].price, "power-bill")
            if pt_g > 0:
                self._transfer(ref.id, "repair-yard", pt_g * self.goods["parts"].price, "parts-buy")
            self._produce_good("water", int(st * 9.0 * (0.55 + 0.22 * pw_g / pw_n + 0.23 * pt_g / pt_n)))

            if not self._is_ice_export_paused():
                w = self.goods["water"]
                levy_pct = 0.24 if self.emergency_levy else 0.14
                wc = self.water_contract
                # A. American 2151 Water Agreement first call
                if wc is not None and wc.active and wc.called_this_year < wc.yearly_quota and w.stock > int(w.used_per_day * 8.0):
                    sold_c = self._consume_good("water", min(int(100 * s), wc.yearly_quota - wc.called_this_year, w.stock - int(w.used_per_day * 8.0)))
                    if sold_c > 0:
                        wc.called_this_year += sold_c
                        wc.total_called += sold_c
                        gross_c = sold_c * wc.fixed_price
                        self._transfer(OFF_STATION, ref.id, gross_c, "water-contract-export")
                        self.water_export_rev_month += gross_c
                        self._transfer(ref.id, "ceres-council", int(gross_c * levy_pct), "water-levy")

                # B. Named 2180 Belt buyers — each has a real price ceiling and can REFUSE!
                spot_price = w.price
                buffer = int(w.used_per_day * 9.2)
                for b_name, base_ord, max_p in WATER_BUYERS:
                    if w.stock <= buffer:
                        break
                    ceiling = int(round(max_p * (0.90 + 0.18 * self.belt_demand)))
                    if spot_price > ceiling:
                        self.buyer_refusals_total += 1
                        if self.day % 14 == 0:
                            self._emit("trade", "port-office", [], [ref.id], f"{b_name} refused Ceres water at {spot_price} scrip/t (ceiling {ceiling}).")
                        continue
                    disc_mult = 2.4 if spot_price < ceiling // 2 else (1.5 if spot_price < ceiling - 4 else 1.0)
                    qty = min(int(base_ord * s * demand_mult * disc_mult), w.stock - buffer)
                    sold = self._consume_good("water", qty)
                    if sold > 0:
                        gross = sold * spot_price
                        self._transfer(OFF_STATION, ref.id, gross, "water-export")
                        self.water_export_rev_month += gross
                        self._transfer(ref.id, "ceres-council", int(gross * levy_pct), "water-levy")

        # 4. Food production
        vats = self.employers["ceres-vats"]
        if vats.status != "failed":
            st = self._effective_staff("ceres-vats") * max(0.35, self._throttle_factor("food", 13.5) if self.goods["food"].price <= self.goods["food"].base_price else 1.0)
            wn, pn, spn = max(1, int(st * 1.9)), max(1, int(st * 1.4)), max(1, int(round(st * 0.10)))
            wg, pg, spg = self._consume_good("water", wn), self._consume_good("power", pn), self._consume_good("parts", spn)
            if wg > 0:
                self._transfer(vats.id, "occator-refinery", wg * self.goods["water"].price, "water-buy")
            if pg > 0:
                self._transfer(vats.id, "ceres-power", pg * self.goods["power"].price, "power-bill")
            if spg > 0:
                self._transfer(vats.id, "repair-yard", spg * self.goods["parts"].price, "parts-buy")
            self._produce_good("food", int(st * 17.5 * (0.35 + 0.25 * wg / wn + 0.25 * pg / pn + 0.15 * spg / spn)))

        counter = self.employers["wanjiru-counter"]
        if counter.status != "failed":
            pg = self._consume_good("power", max(1, int(self._effective_staff("wanjiru-counter") * 0.5)))
            if pg > 0:
                self._transfer(counter.id, "ceres-power", pg * self.goods["power"].price, "power-bill")

        for eid, mult, reason in (("port-office", 46, "berth-fee"), ("claims-exchange", 58, "claim-filing")):
            e = self.employers[eid]
            if e.status != "failed":
                self._transfer(OFF_STATION, e.id, int(self._effective_staff(eid) * mult * demand_mult), reason)
        hiring = self.employers["hiring-hall"]
        if hiring.status != "failed":
            fee = int(self._effective_staff("hiring-hall") * 40 * demand_mult)
            self._transfer("occator-refinery", hiring.id, fee // 2, "freight-handling")
            self._transfer(OFF_STATION, hiring.id, fee - fee // 2, "cargo-handling")
        clinic = self.employers["clinic-spinning-ward"]
        if clinic.status != "failed":
            st = self._effective_staff("clinic-spinning-ward")
            pg, spg = self._consume_good("power", max(1, int(st * 0.85))), self._consume_good("parts", max(1, int(round(st * 0.08))))
            if pg > 0:
                self._transfer(clinic.id, "ceres-power", pg * self.goods["power"].price, "power-bill")
            if spg > 0:
                self._transfer(clinic.id, "repair-yard", spg * self.goods["parts"].price, "parts-buy")
            self._transfer(OFF_STATION, clinic.id, int(st * 54 * self.belt_demand), "centrifuge-clinic")
        bots = self.employers["emeka-bots"]
        if bots.status != "failed":
            st = self._effective_staff("emeka-bots")
            spg = self._consume_good("parts", max(1, int(round(st * 0.16))))
            if spg > 0:
                self._transfer(bots.id, "repair-yard", spg * self.goods["parts"].price, "parts-buy")
            rent_r = int(st * 56)
            self._transfer("occator-refinery", bots.id, rent_r // 2, "bot-rental")
            self._transfer("hiring-hall", bots.id, rent_r - rent_r // 2, "bot-rental")
        couriers = self.employers["amara-couriers"]
        if couriers.status != "failed":
            for cid in ("port-office", "claims-exchange", "repair-yard", "occator-refinery", "ring-housing"):
                cl = self.employers[cid]
                if cl.status != "failed" and cl.revenue_today > 200:
                    self._transfer(cid, couriers.id, max(1, int(cl.revenue_today * 0.03)), "courier-fee")
        for hid, rc in (("deck-housing", deck_res), ("ring-housing", ring_res)):
            h = self.employers[hid]
            if h.status != "failed":
                pg = self._consume_good("power", max(1, rc // 6))
                spg = self._consume_good("parts", max(1, rc // (32 if hid == "ring-housing" else 40)))
                if pg > 0:
                    self._transfer(h.id, "ceres-power", pg * self.goods["power"].price, "power-bill")
                if spg > 0:
                    self._transfer(h.id, "repair-yard", spg * self.goods["parts"].price, "parts-buy")

    def _run_council_and_air(self) -> None:
        council, air, reg = self.employers["ceres-council"], self.employers["ishaan-air-plant"], self.employers["civic-registry"]
        own_res = int(council.staff * council.wage * 2.5)
        if air.status == "failed" and council.cash >= max(int(12000 * self.scale), air.target_staff * air.wage * 6) + own_res:
            rc = max(int(12000 * self.scale), air.target_staff * air.wage * 6)
            self._transfer(council.id, air.id, rc, "council-budget")
            air.status, air.loss_days, air.hours_cut, air.wage = "open", 0, False, max(air.wage, 54)
            self._emit("air", air.place, [], [council.id, air.id], f"Ceres Council reopened Air Plant & Scrubbers with {rc:,} scrip.")

        if (self.air_health < 88.0 or (air.status != "failed" and air.cash < air.staff * air.wage * 4)) and not self.emergency_levy:
            self.emergency_levy, self.emergency_levy_days = True, 0
            self._emit("air", "outer-rings-terrace", [], [council.id, air.id], f"Ceres Council passed an emergency Air Right levy (air {self.air_health:.0f}%).")
        elif self.emergency_levy:
            self.emergency_levy_days += 1
            if self.air_health >= 95.0 and air.cash >= air.staff * air.wage * 12 and self.emergency_levy_days >= 20:
                self.emergency_levy = False
                self._emit("air", "outer-rings-terrace", [], [council.id], "Ceres Council lifted the emergency Air Right levy.")

        dock_p, prop_p = (0.12 if self.emergency_levy else 0.06), (0.30 if self.emergency_levy else 0.22)
        for eid in ("repair-yard", "port-office", "claims-exchange"):
            e = self.employers[eid]
            if e.status != "failed" and e.revenue_today > 0:
                self._transfer(eid, council.id, max(1, int(e.revenue_today * dock_p)), "dock-dues")
        for hid in ("deck-housing", "ring-housing"):
            h = self.employers[hid]
            if h.status != "failed" and h.revenue_today > 0:
                self._transfer(h.id, council.id, max(1, int(h.revenue_today * prop_p)), "property-tax")

        pn, pwn = max(1, int(2.6 * self.scale)), max(1, int(12 * self.scale))
        an = int(air.target_staff * air.wage * 1.12) + pn * self.goods["parts"].price + pwn * self.goods["power"].price if air.status != "failed" else 0
        rn = int(reg.target_staff * reg.wage * 1.06) if reg.status != "failed" else 0
        dist = max(0, council.cash - own_res)
        if an + rn > 0 and dist > 0:
            sc = min(1.0, dist / (an + rn))
            if an > 0:
                self._transfer(council.id, air.id, int(an * sc), "council-budget")
            if rn > 0:
                self._transfer(council.id, reg.id, int(rn * sc), "council-budget")
        if air.status != "failed":
            st = self._effective_staff("ishaan-air-plant")
            spg, pg = self._consume_good("parts", pn), self._consume_good("power", pwn)
            if spg > 0:
                self._transfer(air.id, "repair-yard", spg * self.goods["parts"].price, "parts-buy")
            if pg > 0:
                self._transfer(air.id, "ceres-power", pg * self.goods["power"].price, "power-bill")
            eff = 0.5 * min(1.0, st / max(1, air.target_staff)) + 0.25 * (spg / pn) + 0.25 * (pg / pwn)
            self.air_health = min(100.0, self.air_health + 1.4) if eff >= 0.80 else max(0.0, self.air_health - (0.5 if eff >= 0.58 else 2.4))
        else:
            self.air_health = max(0.0, self.air_health - 4.0)

    def _run_cohorts_day(self, dow: int) -> None:
        fp = self.goods["food"].price
        pwb, wtb = max(1, self.goods["power"].price // 2), max(1, self.goods["water"].price // 4)
        work_day, wanjiru_open, do_dep = dow < 6, self.employers["wanjiru-counter"].status != "failed", (self.day % 7 == 3)
        for c in self.cohorts.values():
            if c.count <= 0:
                continue
            acct = c.account_id
            eid = TRADE_TO_EMPLOYER.get(c.trade)
            if work_day and eid and c.employed > 0:
                emp = self.employers[eid]
                if emp.status != "failed":
                    ew = c.employed if c.ring == "company-decks" else (c.employed * 5) // 6
                    self._transfer(emp.id, acct, ew * int(emp.wage * (0.75 if emp.hours_cut else 1.0)), "payroll")

            want = c.count * 2
            aff = c.money // max(1, fp)
            if aff < want and c.deposit > 0 and self.employers["ceres-credit"].cash > 0:
                pull = min(c.deposit, (want - aff) * fp, self.employers["ceres-credit"].cash)
                if pull > 0:
                    self._transfer("ceres-credit", acct, pull, "deposit-withdrawal")
                    c.deposit -= pull
                    aff = c.money // max(1, fp)
            got = self._consume_good("food", min(want, aff))
            if got > 0:
                if wanjiru_open:
                    wc_q = got // 4
                    if wc_q > 0:
                        self._transfer(acct, "wanjiru-counter", wc_q * fp, "food")
                        self._transfer("wanjiru-counter", "ceres-vats", (wc_q * fp * 72) // 100, "wholesale-food")
                    if got - wc_q > 0:
                        self._transfer(acct, "ceres-vats", (got - wc_q) * fp, "food")
                else:
                    self._transfer(acct, "ceres-vats", got * fp, "food")

            ll = "deck-housing" if c.ring == "company-decks" else "ring-housing"
            if self.employers[ll].status != "failed":
                dr = c.count * c.rent_per_day
                paid = self._transfer(acct, ll, dr, "rent")
                if paid < dr and c.deposit > 0 and self.employers["ceres-credit"].cash > 0:
                    pull = min(c.deposit, dr - paid, self.employers["ceres-credit"].cash)
                    if pull > 0:
                        self._transfer("ceres-credit", acct, pull, "deposit-withdrawal")
                        c.deposit -= pull
                        self._transfer(acct, ll, dr - paid, "rent")

            pw_q = c.count // 3
            if pw_q > 0:
                if self._consume_good("power", pw_q) > 0:
                    self._transfer(acct, "ceres-power", pw_q * pwb, "power-bill")
                if self._consume_good("water", pw_q) > 0:
                    self._transfer(acct, "occator-refinery", pw_q * wtb, "water-buy")

            if do_dep:
                cushion = c.count * (650 if c.ring != "outer" else 1800)
                if c.money > cushion + c.count * 200:
                    moved = self._transfer(acct, "ceres-credit", (c.money - cushion) // 3, "deposit")
                    c.deposit += moved

    # ------------------------------------------------------------------
    # Founding Shares: Royalties, Duty, Proxies (debt, distance, boredom)
    # ------------------------------------------------------------------
    def _run_monthly_shares_and_proxies(self) -> None:
        self.shares.expire_proxies(self.day)
        ref = self.employers["occator-refinery"]
        pool = min(ref.cash // 2, int(self.water_export_rev_month * 0.18))
        per_share = pool // TOTAL_SHARES if pool > 0 else 0
        self.last_water_royalty_per_share = per_share
        self.water_export_rev_month = 0

        if per_share > 0:
            for r in self.shares.ranges:
                amt = r.count * per_share
                self._transfer(ref.id, r.proxy if (r.proxy and r.proxy in self.employers) else r.holder, amt, "water-royalty-proxy" if r.proxy else "water-royalty")

        duty_fee = 44
        ncs = [c for c in self.cohorts.values() if not c.shareholder and c.ring == "company-decks" and c.count > 0]
        worked_m = hired_m = 0
        for idx, c in enumerate(c for c in self.cohorts.values() if c.shareholder and c.shares > 0):
            if c.serious:
                worked_m += c.shares
            else:
                hired_m += c.shares
                if ncs:
                    self._transfer(c.account_id, ncs[idx % len(ncs)].account_id, c.shares * duty_fee, "duty-shift")
        self.shares.duty_worked_month, self.shares.duty_hired_month = worked_m, hired_m
        self.shares.duty_worked_total += worked_m
        self.shares.duty_hired_total += hired_m

        # Proxies driven by DEBT, DISTANCE (remote heirs), and BOREDOM (quiet prosperity)!
        adv_per_share = max(60, per_share * 10)
        usna = self.employers["usna-finance"]
        boredom = 0.025 if (self.air_health >= 95.0 and not self.emergency_levy) else 0.005
        debt_pressure = 0.04 if self.cohort_loan_balance > int(400_000 * self.scale) else 0.01
        prev_prox = self.shares.vote_tally()["proxied_total"]
        for c in self.cohorts.values():
            if not c.shareholder or c.shares <= 0 or c.serious or c.count <= 0:
                continue
            pc = (c.money + c.deposit) // c.count
            rate = (0.14 if pc < 450 else 0.05 if pc < 1500 else 0.015) + boredom + debt_pressure
            want = int(c.shares * rate)
            if want <= 0:
                continue
            backer = usna if (self.rng.random() < 0.65 and usna.cash >= want * adv_per_share) else ref
            if backer.cash < adv_per_share:
                continue
            signed = self.shares.grant_proxy(c.account_id, min(want, backer.cash // adv_per_share), backer.id, self.day + 365)
            if signed > 0:
                self._transfer(backer.id, c.account_id, signed * adv_per_share, "proxy-advance")

        # Distance proxies: remote heirs who emigrated keep shares under company proxy
        if self.remote_share_holders > 0 and usna.cash >= adv_per_share * 10:
            for c in self.cohorts.values():
                if c.shareholder and not c.serious and c.shares >= 10:
                    s_r = self.shares.grant_proxy(c.account_id, min(15, self.remote_share_holders // 100), usna.id, self.day + 365)
                    if s_r > 0:
                        self._transfer(usna.id, c.account_id, s_r * adv_per_share, "proxy-advance")
                        break

        # Rare sale from ruin
        sale_p = max(350, adv_per_share * 3)
        for c in self.cohorts.values():
            if c.shareholder and c.shares > 0 and c.count > 0 and ((c.money + c.deposit) // c.count) < 200 and self.rng.random() < 0.05:
                qty = min(c.shares, self.rng.randint(1, 3))
                if usna.cash >= qty * sale_p:
                    moved = self.shares.transfer_some(c.account_id, usna.id, qty, clear_proxy=True, new_serious=False)
                    if moved > 0:
                        c.shares -= moved
                        self._transfer(usna.id, c.account_id, moved * sale_p, "share-sale")
                        self.shares.sales_from_ruin += moved
                        self._emit("share", "claims-exchange", [], [usna.id], f"Ruined shareholders sold {moved} founding certificate(s) to {usna.name} for {moved*sale_p:,} scrip.")

        vt = self.shares.vote_tally()
        if abs(vt["proxied_total"] - prev_prox) >= 400:
            self._emit("votes", "civic-registry", [], ["usna-finance", "occator-refinery"],
                       f"Proxied founding votes shifted from {prev_prox:,} to {vt['proxied_total']:,} ({vt['serious_direct']:,} serious held direct).")
        self.shares.history.append({"day": self.day, **vt})

    def _distribute_owner_profits(self) -> None:
        fam_cohorts = [c for c in self.cohorts.values() if c.shareholder and c.shares > 0]
        tot_sh = sum(c.shares for c in fam_cohorts)
        for e in self.employers.values():
            if e.status == "failed" or e.kind in ("council", "registry", "air"):
                continue
            owners = self.owners.get(e.id)
            if not owners:
                continue
            reserve = max(int(12000 * self.scale), e.staff * e.wage * 22)
            if e.cash <= reserve + int(1000 * self.scale):
                continue
            pool = ((e.cash - reserve) * (75 if e.kind in ("power", "usna") else 50)) // 100
            for ok, pct in owners.items():
                amt = (pool * pct) // 100
                if amt <= 0:
                    continue
                if ok == "off-station":
                    self._transfer(e.id, OFF_STATION, amt, "usna-dividend")
                elif ok == "families" and tot_sh > 0:
                    for c in fam_cohorts:
                        part = (amt * c.shares) // tot_sh
                        if part > 0:
                            self._transfer(e.id, c.account_id, part, "family-dividend")
                elif ok.startswith("person:") and ok[7:] in self.people:
                    paid = self._transfer(e.id, ok[7:], min(amt, 2000), "owner-draw")
                    if paid > 0:
                        self._note_choice(self.people[ok[7:]], f"Drew {paid} scrip profit from {e.name}.", tag="owner-draw")
                elif ok in self.employers and ok != e.id:
                    self._transfer(e.id, ok, amt, "council-dividend" if ok == "ceres-council" else "usna-equity-dividend")

    def _run_capital_reinvestment(self) -> None:
        for e in self.employers.values():
            if e.status == "failed" or e.kind in ("council", "registry", "credit", "usna"):
                continue
            reserve = max(int(12000 * self.scale), e.staff * e.wage * 30)
            if e.cash > reserve + int(3000 * self.scale):
                spent = self._transfer(e.id, OFF_STATION, min(int(20000 * self.scale), (e.cash - reserve) // 4), "import-equipment")
                if spent > 0:
                    e.equipment_health = min(100, e.equipment_health + 16)
                    e.productivity_bonus = min(1.30, e.productivity_bonus + 0.012)

    def _run_residents_day(self, dow: int) -> None:
        fp = self.goods["food"].price
        pwb, wtb = max(1, self.goods["power"].price // 2), max(1, self.goods["water"].price // 4)
        air_pen = (82.0 - self.air_health) * 0.0009 if self.air_health < 82 else 0.0
        do_util, do_wk, do_dep = (self.day % 3 == 0), (self.day % 7 == 0), (self.day % 7 == 3)
        owned_open = {e.owner_id for e in self.employers.values() if e.owner_id and e.status != "failed"} if do_wk else set()

        for p in self.people.values():
            p.fed_today = 0
            if p.sick_days > 0:
                p.sick_days -= 1
                paid = self._transfer(p.id, "clinic-spinning-ward", 25, "clinic-fee") if self.employers["clinic-spinning-ward"].status != "failed" else 0
                p.health = min(100, p.health + (12 if paid > 0 else 5))
            elif p.doing != "away" and self.rng.random() < (0.0018 + air_pen + (0.015 if p.missed_meals >= 2 else 0.0)):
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
                    # Personal log only (do NOT spam global events with routine training completions!)
                    self._note_choice(p, f"Finished apprenticeship in {self.content.skills[sid].name}.")

            mi = False
            if p.employer and p.doing != "away" and p.sick_days == 0 and p.training_days_left == 0:
                e = self.employers[p.employer]
                if e.status != "failed" and (p.routine.days_mask & (1 << dow)):
                    if self._transfer(e.id, p.id, int(p.wage * (0.75 if e.hours_cut else 1.0)), "payroll") > 0:
                        mi = e.includes_meal
                        if p.owns_bot:
                            self._transfer("occator-refinery", p.id, 14, "bot-dividend")
                    else:
                        e.loss_days += 1

            p.unemployed_days = p.unemployed_days + 1 if (p.employer is None and p.doing != "away") else 0
            if mi and self._consume_good("food", 1) > 0:
                p.fed_today += 1
            for _ in range(1 if mi else 2):
                if p.doing == "away":
                    p.fed_today += 1
                    continue
                if p.money >= fp and self._consume_good("food", 1) > 0:
                    self._transfer(p.id, "ceres-vats", fp, "food")
                    p.fed_today += 1
                elif p.deposit >= fp and self.employers["ceres-credit"].cash >= fp:
                    self._transfer("ceres-credit", p.id, fp, "deposit-withdrawal")
                    p.deposit -= fp
                    if self._consume_good("food", 1) > 0:
                        self._transfer(p.id, "ceres-vats", fp, "food")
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
                    ll = "deck-housing" if p.home.startswith("old-company") else "ring-housing"
                    if self.employers[ll].status != "failed":
                        if self._transfer(p.id, ll, rent, "rent") < rent:
                            p.rent_arrears += 1
                            p.credit_score = max(10, p.credit_score - 2)
                            if p.rent_arrears >= 7:
                                self._evict_or_downgrade(p)
                        else:
                            p.rent_arrears = max(0, p.rent_arrears - 1)
                if do_util:
                    if self._consume_good("power", 1) > 0 and p.money >= pwb:
                        self._transfer(p.id, "ceres-power", pwb, "power-bill")
                    if self._consume_good("water", 1) > 0 and p.money >= wtb:
                        self._transfer(p.id, "occator-refinery", wtb, "water-buy")

            if do_wk and p.doing != "away":
                self._pursue_ambition(p, owned_open)
            if do_dep and p.money > 900:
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
        if p.id not in owned_open and p.ambition == "learn-trade" and p.training_days_left == 0 and p.sick_days == 0:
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
        lendable = credit.cash - int(total_dep * 0.25)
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
        if total_dep <= 0 or credit.cash < int(total_dep * 0.30):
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
        tp, cp = max(int(120 * self.scale), int(parts.used_per_day * parts.target_days * 0.85)), max(int(180 * self.scale), int(parts.used_per_day * parts.target_days * 1.08))
        if parts.pending_import_qty == 0 and parts.stock < tp:
            imp = self.employers["repair-yard"] if self.employers["repair-yard"].cash >= parts.import_price * 20 else self.employers["occator-refinery"]
            qty = min(cp - parts.stock, int(220 * self.scale), imp.cash // max(1, parts.import_price))
            if qty > 0:
                self._transfer(imp.id, OFF_STATION, qty * parts.import_price, "import-parts")
                parts.pending_import_qty, parts.pending_import_day = qty, self.day + self.rng.randint(3, 6)

        food = self.goods["food"]
        tf, cf = max(int(900 * self.scale), int(food.used_per_day * food.target_days * 0.85)), max(int(1200 * self.scale), int(food.used_per_day * food.target_days * 1.08))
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
                e.hours_cut, e.status = True, "strained"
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
        for c in list(self.cohorts.values()):
            if TRADE_TO_EMPLOYER.get(c.trade) == e.id and c.count > 0:
                dst = self._ensure_cohort(c.ring, "unemployed", c.age_band, c.means_band, c.shareholder, serious=c.serious)
                self._move_cohort_people(c, dst, c.count, transfer_shares=c.shareholder)
        e.staff = 0
        self.failures_month += 1
        self._emit("failure", e.place, [], [e.id], f"{e.name} closed after running out of operating cash.")

    def _update_prices(self) -> None:
        # Tighter deadbands so prices actually respond to real supply/demand & wage/input pressure
        if self.day % 2 != 0:
            for g in self.goods.values():
                g.made_per_day = (g.made_per_day * 6 + g.made_today) // 7
                g.used_per_day = (g.used_per_day * 6 + g.used_today) // 7
            return
        for g in self.goods.values():
            g.made_per_day = (g.made_per_day * 6 + g.made_today) // 7
            g.used_per_day = (g.used_per_day * 6 + g.used_today) // 7
            ratio = g.stock / max(1, g.used_per_day * g.target_days)
            old_p = g.price
            delta = 0
            if g.id == "power":
                if ratio < 0.78:
                    delta = max(1, round(g.base_price * 0.12))
                elif ratio < 0.94:
                    delta = 1
                elif ratio > 1.24:
                    delta = -max(1, round(g.base_price * 0.10))
                elif ratio > 1.08:
                    delta = -1
            else:
                up, dn = max(1, round(g.base_price * 0.08)), max(1, round(g.base_price * 0.06))
                if ratio < 0.50:
                    delta = up * 2
                elif ratio < 0.91:
                    delta = up
                elif ratio > 1.55:
                    delta = -dn * 2
                elif ratio > 1.13:
                    delta = -dn
            if delta != 0:
                g.price = max(1, g.price + delta)
                if abs(g.price - old_p) >= max(2, g.base_price // 4) and self.day % 10 == 0:
                    self._emit("price", "docks-concourse", [], [], f"{g.name} moved to {g.price} scrip/{g.unit} (stock {g.stock:,} {g.unit}).")

    def _snapshot_month(self) -> None:
        tot = self._compute_totals()
        self.monthly_history.append({
            "month": self.day // 30, "day": self.day,
            "population": tot["population"], "employed": tot["employed"], "seeking": tot["seeking"],
            "median_savings": tot["median_savings"], "top_tenth_share": tot["top_tenth_share"],
            "money_on_station": tot["money_on_station"],
            "money_in": self.money_in_month, "money_out": self.money_out_month,
            "prices": {gid: g.price for gid, g in self.goods.items()},
            "shortages": dict(self.shortages_month), "failures": self.failures_month,
            "loans_issued": self.loans_month, "active_loans": tot["loans"],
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
        sh_cohorts = [c for c in self.cohorts.values() if c.shareholder and c.count > 0]
        ns_cohorts = [c for c in self.cohorts.values() if not c.shareholder and c.count > 0]
        sh_avg = (sum(c.money + c.deposit for c in sh_cohorts) // max(1, sum(c.count for c in sh_cohorts))) if sh_cohorts else 0
        ns_avg = (sum(c.money + c.deposit for c in ns_cohorts) // max(1, sum(c.count for c in ns_cohorts))) if ns_cohorts else 0
        self.yearly_history.append({
            "year": self.day // 365, "day": self.day,
            "population": tot["population"],
            "employed": tot["employed"],
            "employed_pct": round(100.0 * tot["employed"] / max(1, tot["population"]), 1),
            "median_savings": tot["median_savings"],
            "top_tenth_share": tot["top_tenth_share"],
            "sh_avg": sh_avg, "ns_avg": ns_avg,
            "money_on_station": tot["money_on_station"],
            "air_health": tot["air_health"],
            "prices": {gid: g.price for gid, g in self.goods.items()},
            "wages": {eid: self.employers[eid].wage for eid in ("occator-refinery", "ceres-power", "ishaan-air-plant", "ceres-vats")},
            "shortage_days": {gid: g.shortage_days for gid, g in self.goods.items()},
            "credit_cash": self.employers["ceres-credit"].cash,
            "loan_balance": self.cohort_loan_balance,
            "defaults_total": self.defaults_total,
            "loans_total": self.loans_issued_total,
            "refinery_cash": self.employers["occator-refinery"].cash,
            "power_cash": self.employers["ceres-power"].cash,
            "usna_cash": self.employers["usna-finance"].cash,
            "council_cash": self.employers["ceres-council"].cash,
            "employers_open": sum(1 for e in self.employers.values() if e.status != "failed"),
            "employers_total": len(self.employers),
            "founded": self.ventures_founded_total,
            "buyouts": self.buyouts_total,
            "buyer_refusals": self.buyer_refusals_total,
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
            "loans": len(self.loans) + self.cohort_loans_active,
            "defaults": self.defaults_total, "air_health": round(self.air_health, 1),
        }

    # ------------------------------------------------------------------
    # Public Read Views (exact agreed boundary)
    # ------------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        now_dt = self.start_dt + timedelta(minutes=self.sim_minutes)
        mod, dow = self.sim_minutes % MINUTES_PER_DAY, (self.start_dt.weekday() + (self.sim_minutes // MINUTES_PER_DAY)) % 7
        counts: dict[str, int] = {pid: 0 for pid in self.places}
        for c in self.cohorts.values():
            counts[RING_HOME_PLACE[c.ring]] += c.count
        people_out: list[dict[str, Any]] = []
        for pid in self._people_order:
            p = self.people[pid]
            if p.to is not None and p.arrive_min is not None and self.sim_minutes >= p.arrive_min:
                cp, tp, ai = p.to, None, None
            else:
                cp, tp = p.place, p.to
                ai = _format_iso(self.start_dt + timedelta(minutes=p.arrive_min)) if p.arrive_min is not None else None
            if p.doing != "away" and cp in counts:
                counts[cp] += 1
            people_out.append({"id": p.id, "name": p.name, "place": cp, "to": tp, "arrives": ai, "doing": p.doing, "employer": p.employer})
        return {
            "schema": 1, "time": _format_iso(now_dt), "seed": self.seed,
            "places": [{"id": pl.id, "name": pl.name, "ring": pl.ring, "kind": pl.kind, "people": counts.get(pl.id, 0), "open": self._is_place_open(pl.id, mod, dow)} for pl in self.places.values()],
            "people": people_out,
            "employers": [{"id": e.id, "name": e.name, "place": e.place, "staff": e.staff, "openings": max(0, e.target_staff - e.staff) if e.status != "failed" else 0, "wage": e.wage, "cash": e.cash, "status": e.status} for e in self.employers.values()],
            "ships": [{"id": s.id, "name": s.name, "state": s.state, "place": s.berth if s.state == "docked" else "space", "departs": _format_iso(self.start_dt + timedelta(minutes=s.next_depart_min if s.state == "docked" else s.last_depart_min)), "arrives": _format_iso(self.start_dt + timedelta(minutes=s.arrive_min)) if s.arrive_min is not None else None, "crew": list(s.crew_ids) + list(s.hired_hand_ids)} for s in self.ships.values()],
            "goods": [{"id": g.id, "name": g.name, "stock": g.stock, "unit": g.unit, "price": g.price, "made_per_day": g.made_per_day, "used_per_day": g.used_per_day} for g in self.goods.values()],
            "totals": self._compute_totals(),
            "cost": {"sim_minutes": self.sim_minutes, "cpu_seconds": round(self.cpu_seconds, 4), "events": self.total_events, "state_bytes": self.estimate_state_bytes(), "model_calls": 0},
        }

    def person(self, person_id: str) -> dict[str, Any] | None:
        p = self.people.get(person_id)
        if p is None and person_id.startswith("grp:"):
            parts = person_id.split(":")
            if len(parts) >= 2:
                p = self.promote_from_cohort(parts[1], person_id)
        if p is None:
            return None
        al = [{"id": ln.id, "remaining": ln.remaining, "daily_payment": ln.daily_payment, "missed_days": ln.missed_days} for ln in self.loans if ln.borrower_id == p.id and ln.status == "active"]
        return {
            "id": p.id, "name": p.name, "age": p.age, "written": p.written, "home": p.home,
            "place": p.place, "to": p.to, "arrives": _format_iso(self.start_dt + timedelta(minutes=p.arrive_min)) if p.arrive_min is not None else None,
            "doing": p.doing, "employer": p.employer, "job_title": p.job_title, "wage": p.wage,
            "money": p.money, "deposit": p.deposit, "health": p.health, "sick_days": p.sick_days,
            "seeking": p.seeking, "ambition": p.ambition, "skills": dict(p.skills),
            "ties": [{"to": t[0], "kind": t[1], "trust": t[2]} for t in p.ties],
            "owns_bot": p.owns_bot, "bot_payments_left": p.bot_payments_left, "rent_arrears": p.rent_arrears,
            "credit_score": p.credit_score, "loans": al,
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
    # Serialization (exact lossless round-trip)
    # ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        ver, internal, gauss = self.rng.getstate()
        wc = self.water_contract
        return {
            "schema": 4, "seed": self.seed, "start_iso": _format_iso(self.start_dt),
            "rng_state": [ver, list(internal), gauss], "sim_minutes": self.sim_minutes, "day": self.day,
            "total_population": self.total_population, "expected_population": self.expected_population,
            "births_total": self.births_total, "deaths_total": self.deaths_total,
            "arrivals_total": self.arrivals_total, "departures_total": self.departures_total,
            "scale": self.scale, "cpu_seconds": self.cpu_seconds, "group_cpu_seconds": self.group_cpu_seconds,
            "indiv_cpu_seconds": self.indiv_cpu_seconds, "event_seq": self.event_seq,
            "total_events": self.total_events, "events": list(self.events),
            "initial_money": self.initial_money, "money_in": self.money_in, "money_out": self.money_out,
            "money_in_month": self.money_in_month, "money_out_month": self.money_out_month,
            "water_export_rev_month": self.water_export_rev_month,
            "last_water_royalty_per_share": self.last_water_royalty_per_share,
            "usna_finance_start_share": self.usna_finance_start_share,
            "ledger_by_reason": self.ledger_by_reason, "belt_demand": self.belt_demand,
            "emergency_levy": self.emergency_levy, "emergency_levy_days": self.emergency_levy_days,
            "renew_water_contract": self.renew_water_contract, "buyer_refusals_total": self.buyer_refusals_total,
            "cohort_loan_balance": self.cohort_loan_balance, "cohort_loans_active": self.cohort_loans_active,
            "cohort_defaults_total": self.cohort_defaults_total, "remote_share_holders": self.remote_share_holders,
            "pause_ice_exports_range": list(self.pause_ice_exports_range) if self.pause_ice_exports_range else None,
            "half_power_range": list(self.half_power_range) if self.half_power_range else None,
            "promoted_count": self.promoted_count, "air_health": self.air_health,
            "next_loan_id": self._next_loan_id, "defaults_total": self.defaults_total,
            "loans_issued_total": self.loans_issued_total, "shortages_month": self.shortages_month,
            "failures_month": self.failures_month, "defaults_month": self.defaults_month,
            "loans_month": self.loans_month, "job_switches_month": self.job_switches_month,
            "hires_month": self.hires_month, "layoffs_month": self.layoffs_month,
            "layoffs_total": self.layoffs_total, "illness_month": self.illness_month,
            "ventures_founded_total": self.ventures_founded_total, "buyouts_total": self.buyouts_total,
            "next_venture_id": self.next_venture_id, "monthly_history": self.monthly_history,
            "yearly_history": self.yearly_history, "tracked_ids": self.tracked_ids,
            "tracked_logs": self.tracked_logs, "tracked_owner_draws": self.tracked_owner_draws,
            "owners": self.owners, "shares": self.shares.to_dict(),
            "water_contract": [wc.id, wc.seller, wc.buyer, wc.yearly_quota, wc.fixed_price, wc.start_day, wc.end_day, wc.called_this_year, wc.total_called, wc.active, wc.renewed, wc.year_index] if wc else None,
            "cohorts": [[c.id, c.ring, c.trade, c.age_band, c.means_band, c.shareholder, c.count, c.employed, c.money, c.deposit, c.shares, c.serious, c.proxied_shares, c.proxy_company, c.rent_per_day, c.wage_per_day] for c in self.cohorts.values()],
            "goods": {gid: [g.id, g.name, g.unit, g.stock, g.price, g.base_price, g.target_days, g.import_price, g.made_today, g.used_today, g.made_per_day, g.used_per_day, g.shortage_days, g.shortage_today, g.pending_import_qty, g.pending_import_day] for gid, g in self.goods.items()},
            "employers": {eid: [e.id, e.name, e.place, e.kind, e.skill_id, e.owner_id, e.cash, e.wage, e.base_wage, e.target_staff, e.min_staff, e.staff, e.status, e.unfilled_days, e.loss_days, e.revenue_today, e.payroll_today, e.hours_cut, e.includes_meal, e.earth_owned_pct, e.equipment_health, e.productivity_bonus, e.last_layoff_day, e.founded_day] for eid, e in self.employers.items()},
            "ships": {sid: [s.id, s.name, s.kind, s.berth, s.yard, s.route, s.state, s.cycle_days, s.voyage_days, s.dock_stay_days, s.next_depart_min, s.state_until_min, s.last_depart_min, s.arrive_min, s.crew_ids, s.hired_hand_ids, s.open_berth_pay, s.open_berth_role, s.open_berth_days, s.cargo_water, s.voyages_done, s.delayed_days] for sid, s in self.ships.items()},
            "loans": [[ln.id, ln.borrower_id, ln.borrower_is_employer, ln.principal, ln.remaining, ln.daily_payment, ln.rate_bps_month, ln.opened_day, ln.missed_days, ln.status] for ln in self.loans],
            "people": [[p.id, p.name, p.age, p.written, p.home, p.place, p.to, p.depart_min, p.arrive_min, p.doing, p.employer, p.money, p.deposit, p.skills, p.ties, p.ambition, p.health, p.fed_today, p.seeking, p.job_title, p.wage, [p.routine.days_mask, p.routine.work_start_hour, p.routine.work_end_hour, p.routine.sleep_start_hour, p.routine.sleep_end_hour, p.routine.work_place, p.routine.home_place, p.routine.auto_buy_meal, p.routine.auto_seek_job, p.routine.auto_train], p.ship_id, p.sick_days, p.missed_meals, p.unemployed_days, p.bot_payments_left, p.owns_bot, p.training_skill, p.training_days_left, p.rent_arrears, p.credit_score, p.last_layoff_emp, p.last_layoff_day, p.goal_peak_savings, p.goal_missed_logged, p.choices] for p in (self.people[pid] for pid in self._people_order)],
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
            "sim_minutes", "day", "total_population", "expected_population", "births_total",
            "deaths_total", "arrivals_total", "departures_total", "scale", "cpu_seconds",
            "group_cpu_seconds", "indiv_cpu_seconds", "event_seq", "total_events",
            "initial_money", "money_in", "money_out", "money_in_month", "money_out_month",
            "water_export_rev_month", "last_water_royalty_per_share", "usna_finance_start_share",
            "belt_demand", "emergency_levy", "emergency_levy_days", "renew_water_contract",
            "buyer_refusals_total", "cohort_loan_balance", "cohort_loans_active",
            "cohort_defaults_total", "remote_share_holders", "promoted_count", "air_health",
            "defaults_total", "loans_issued_total", "failures_month", "defaults_month",
            "loans_month", "job_switches_month", "hires_month", "layoffs_month",
            "layoffs_total", "illness_month", "ventures_founded_total", "buyouts_total",
            "next_venture_id",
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
        sim.owners = {k: dict(v) for k, v in data["owners"].items()}
        sim.shares = ShareRegistry.from_dict(data["shares"])
        sim.water_contract = WaterContract(*data["water_contract"]) if data["water_contract"] else None
        for pdef in content.places.values():
            sim.places[pdef.id] = Place(pdef.id, pdef.name, pdef.ring, pdef.kind, pdef.open_days, pdef.open_from, pdef.open_to, RENT_BY_PLACE.get(pdef.id, 0))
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
