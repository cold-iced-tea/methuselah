"""Core deterministic SFC simulation engine for the Ceres living station (2180).

Schema v5 rebuild (see docs/economy.md and docs/economy-design.md):
- True double-entry endogenous banking: Ceres Credit Union (70%) and USNA
  Finance Branch (30%). Every domestic checking (`money`) and savings (`deposit`)
  balance is an exact liability of one of the two banks. Loans create deposits,
  principal repayments destroy them, and defaults write down bank equity.
  Lending throttles smoothly by Capital Adequacy Ratio (CAR), never freezing
  permanently behind a broken deposit floor.
- Three off-station trading partners (Earth, Mars, Metal Belt) as totals with a
  closed multilateral clearing triangle (Earth buys from Mars and Belt), real
  Goods-in-Transit manifests with exact mass balance, voyage-time cargo lag,
  and daily public-quote step size (noting 4-33 light-minute real delays).
- 9 goods: water, propellant, power, food, plastics, metals, parts,
  chips_robots, and drugs. Long-life drugs are inelastic (-0.22), split payment
  between maker (earth-clinics, 72%) and shipper/financier (usna-shipping, 28%),
  and missed doses degrade health and mortality over months.
- Adaptive cost-plus markup pricing with NO 65% markup cap.
- Vacancy- and profit-driven wages (no runway-only compounding), properly sized
  starting working capital, fixed overhead even at 0 staff, and dual insolvency
  (ordinary firms die; vital monopolies restructure and dilute ownership).
- Rare paths reachable and testable: ruined shareholder certificate sale, bank
  receivership/recapitalization, council debt default, and partner default.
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
from .economy import (
    DRUG_MAKER_PCT,
    DRUG_SHIPPER_PCT,
    GOOD_SPECS,
    VITAL_FIRMS,
    BankState,
    CargoInTransit,
    PartnerState,
    init_banks,
    init_partners,
)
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
RING_RANK = {
    "old-company-decks-1": 0,
    "old-company-decks-3": 0,
    "inner-rings-commons": 1,
    "middle-rings-plaza": 2,
    "outer-rings-terrace": 3,
}

# Equity ownership of non-financial firms (Earth/USNA holds ~25.7% total firm equity)
FIRM_OWNERS: dict[str, dict[str, int]] = {
    "occator-refinery":      {"earth": 26, "families": 59, "ceres-council": 15},
    "ceres-power":           {"earth": 26, "families": 59, "ceres-council": 15},
    "ceres-vats":            {"families": 80, "ceres-council": 20},
    "wanjiru-counter":       {"person:wanjiru-lindqvist": 100},
    "ishaan-air-plant":      {"ceres-council": 100},
    "ceres-council":         {"ceres-council": 100},
    "civic-registry":        {"ceres-council": 100},
    "repair-yard":           {"person:petra-solis": 35, "families": 45, "earth": 20},
    "port-office":           {"earth": 35, "ceres-council": 45, "families": 20},
    "hiring-hall":           {"person:chidi-okonkwo": 40, "families": 40, "earth": 20},
    "claims-exchange":       {"person:farid-mensah": 40, "earth": 30, "families": 30},
    "clinic-spinning-ward":  {"families": 60, "ceres-council": 25, "earth": 15},
    "deck-housing":          {"earth": 40, "families": 60},
    "ring-housing":          {"earth": 25, "families": 75},
    "emeka-bots":            {"person:emeka-sorensen": 50, "families": 50},
    "amara-couriers":        {"person:amara-ndiaye": 50, "families": 50},
    "salvage-second-thought":{"person:sanaa-haddad": 60, "families": 40},
    "shipping-lines":        {"earth": 35, "families": 65},
    "ceres-credit":          {"families": 100},
    "usna-finance":          {"earth": 100},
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

# Which employer sells each good on Ceres (receives export/domestic sales, pays imports)
GOOD_PRIMARY_SELLER = {
    "water": "occator-refinery",
    "propellant": "occator-refinery",
    "power": "ceres-power",
    "food": "ceres-vats",
    "plastics": "ceres-vats",
    "metals": "repair-yard",
    "parts": "repair-yard",
    "chips_robots": "repair-yard",
    "drugs": "clinic-spinning-ward",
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
    """Deterministic SFC living-station simulation (2180, ~1.5M pop, schema v5)."""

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

        # SFC accounting (exact whole scrip)
        self.initial_rext = 0
        self.initial_deposits = 0
        self.initial_loans = 0
        self.money_in = 0
        self.money_out = 0
        self.money_in_month = 0
        self.money_out_month = 0
        self.credit_created_total = 0
        self.credit_repaid_total = 0
        self.ledger_by_reason: dict[str, int] = {}
        self.water_export_margin_month = 0
        self.last_water_royalty_per_share = 0
        self.usna_finance_start_share = 0.0

        # Population ledger
        self.total_population = TOTAL_POPULATION_DEFAULT
        self.expected_population = TOTAL_POPULATION_DEFAULT
        self.births_total = 0
        self.deaths_total = 0
        self.drug_deaths_total = 0
        self.arrivals_total = 0
        self.departures_total = 0
        self.remote_share_holders = 0

        # Macro state
        self.air_health = 100.0
        self.emergency_levy = 0
        self.council_defaults_total = 0
        self.water_contract: WaterContract | None = None
        self.renew_water_agreement = False
        self.belt_demand_wave = 1.0
        self.next_venture_id = 1
        self.next_cargo_id = 1
        self._next_loan_id = 1
        self.ship_delay_days_total = 0

        # Shock ranges (optional)
        self.ice_pause_range: tuple[int, int] | None = None
        self.half_power_range: tuple[int, int] | None = None
        self.cut_off_earth_day: int | None = None
        self.cut_off_mars_day: int | None = None
        self.cut_off_belt_day: int | None = None

        # Flow stats
        self.hires_month = 0
        self.layoffs_month = 0
        self.layoffs_total = 0
        self.job_switches_month = 0
        self.illness_month = 0
        self.failures_month = 0
        self.failures_total = 0
        self.restructures_total = 0
        self.buyouts_total = 0
        self.ventures_founded_total = 0
        self.loans_month = 0
        self.defaults_month = 0
        self.loans_issued_total = 0
        self.defaults_total = 0
        self.drug_shortage_months = 0
        self.tax_rate_income_bps = 900    # 9.0%
        self.tax_rate_profit_bps = 1200   # 12.0%

        # World tables
        self.places: dict[str, Place] = {}
        self.goods: dict[str, Good] = {}
        self.employers: dict[str, Employer] = {}
        self.owners: dict[str, dict[str, int]] = {}
        self.banks: dict[str, BankState] = {}
        self.partners: dict[str, PartnerState] = {}
        self.cargo_in_transit: list[CargoInTransit] = []
        self.ships: dict[str, Ship] = {}
        self.people: dict[str, Person] = {}
        self.cohorts: dict[str, Cohort] = {}
        self.loans: list[Loan] = []
        self.shares: ShareRegistry = ShareRegistry()

        self.monthly_reports: list[dict[str, Any]] = []
        self.yearly_reports: list[dict[str, Any]] = []
        self.tracked_ids: list[str] = []
        self.tracked_logs: dict[str, list[str]] = {}
        self.scale = 1.0

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    @classmethod
    def new(
        cls,
        seed: int,
        residents: int = DEFAULT_INDIVIDUALS,
        start: str = DEFAULT_START,
        total_population: int = TOTAL_POPULATION_DEFAULT,
        ice_pause_range: tuple[int, int] | None = None,
        half_power_range: tuple[int, int] | None = None,
        renew_water_agreement: bool = False,
        cut_off_earth_day: int | None = None,
        cut_off_mars_day: int | None = None,
        cut_off_belt_day: int | None = None,
    ) -> "Simulation":
        sim = cls(seed=seed, start_iso=start)
        sim.total_population = max(len(sim.content.residents), int(total_population))
        sim.expected_population = sim.total_population
        sim.scale = sim.total_population / 500.0
        sim.ice_pause_range = ice_pause_range
        sim.half_power_range = half_power_range
        sim.renew_water_agreement = renew_water_agreement
        sim.cut_off_earth_day = cut_off_earth_day
        sim.cut_off_mars_day = cut_off_mars_day
        sim.cut_off_belt_day = cut_off_belt_day
        indiv = max(len(sim.content.residents), min(int(residents), sim.total_population))
        sim._build_world(indiv)
        sim._pick_tracked_residents()
        sim.check_invariants()
        return sim

    def _build_world(self, indiv_count: int) -> None:
        sc = self.scale

        # 1. Places
        for pdef in self.content.places.values():
            self.places[pdef.id] = Place(
                id=pdef.id, name=pdef.name, ring=pdef.ring, kind=pdef.kind,
                open_days=pdef.open_days, open_from=pdef.open_from, open_to=pdef.open_to,
                rent_per_day=RENT_BY_PLACE.get(pdef.id, 0),
            )

        # 2. All 9 Goods (stocks calibrated to target_days at baseline usage)
        # Base daily usage at 1.5M pop (scaled linearly if total_population differs)
        base_used_15m = {
            "water":        780_000,   # domestic + vats + propellant feedstock + exports (~636k exports)
            "propellant":   278_000,   # Mars export
            "power":      1_850_000,   # refinery + vats + air + homes + yard
            "food":       2_700_000,   # ~1.8 meals/person/day (some free w/ jobs)
            "plastics":     135_000,   # vats + housing/seals
            "metals":        72_000,   # repair-yard + upkeep
            "parts":         95_000,   # air plant + refinery + power + repair
            "chips_robots":  46_800,   # automation + capital replacement (~2,050M/yr @ 120)
            "drugs":         60_300,   # long-life doses & clinic care (~1,870M/yr @ 85)
        }
        pop_ratio = self.total_population / 1_500_000.0
        for gid, name, unit, base_p, tgt_d, partner, _vlo, _vhi, imp_p in GOOD_SPECS:
            u = max(1, int(base_used_15m[gid] * pop_ratio))
            st = max(10, u * tgt_d)
            init_markup = 1800 if gid in ("water", "propellant", "power") else (1500 if gid == "food" else 2000)
            self.goods[gid] = Good(
                id=gid, name=name, unit=unit, stock=st, price=base_p, base_price=base_p,
                target_days=tgt_d, import_price=imp_p,
                made_per_day=u, used_per_day=u,
                start_stock=st, expected_used_per_day=u,
                unit_cost=max(1, int(base_p / (1.0 + init_markup / 10000.0))),
                markup_bps=init_markup, peak_markup_bps=init_markup,
            )

        # 3. Employers with REALISTIC firm-sized working capital, fixed capital, overhead & 70/30 bank split
        # (Fixes the old bug where wanjiru-counter 19 staff got 42M scrip!)
        # (id, name, place, kind, skill, owner_id, tgt_staff, min_staff, wage, meal, bank_id, k_base_per_staff, oh_per_staff)
        emp_defs = [
            ("occator-refinery",      "Occator Ice & Refinery", "occator-refinery",     "refinery", "zero-g-rigging",       None,                int(55 * sc), int(32 * sc), 58, False, "ceres-credit", 28000, 12),
            ("ceres-power",           "Ceres Solar & Fusion",   "occator-refinery",     "power",    "life-support",         None,                int(30 * sc), int(18 * sc), 54, False, "usna-finance", 32000, 14),
            ("ceres-vats",            "Ceres Food Vats Co-op",  "inner-rings-commons",  "vats",     "galley-craft",         None,                int(70 * sc), int(40 * sc), 44, True,  "ceres-credit", 10000,  6),
            ("wanjiru-counter",       "Wanjiru's Counter",      "wanjiru-counter",      "food",     "galley-craft",         "wanjiru-lindqvist", 19,           2,            38, True,  "ceres-credit",  3000, 35),
            ("ishaan-air-plant",      "Ceres Air Plant",        "ishaan-air-plant",     "air",      "life-support",         None,                int(30 * sc), int(18 * sc), 54, False, "ceres-credit", 26000, 10),
            ("ceres-council",         "Ceres Council",          "ceres-council",        "council",  "civic-records",        None,                int(25 * sc), int(14 * sc), 54, False, "ceres-credit", 40000,  8),
            ("civic-registry",        "Civic Registry",         "civic-registry",       "registry", "civic-records",        None,                27,           6,            50, False, "ceres-credit",  5000, 20),
            ("repair-yard",           "Dockside Repair Yard",   "repair-yard",          "yard",     "hull-and-seals",       "petra-solis",       int(50 * sc), int(28 * sc), 56, False, "usna-finance", 18000, 10),
            ("port-office",           "Port Authority Office",  "port-office",          "port",     "manifest-and-ledger",  None,                int(35 * sc), int(20 * sc), 52, False, "usna-finance", 14000,  8),
            ("hiring-hall",           "Dock Hiring Hall",       "hiring-hall",          "hiring",   "cargo-handling",       "chidi-okonkwo",     int(60 * sc), int(35 * sc), 40, False, "ceres-credit",  5000,  5),
            ("claims-exchange",       "Claims Exchange",        "claims-exchange",      "claims",   "brokerage-and-escrow", "farid-mensah",      19,           3,            56, False, "usna-finance",  8000, 35),
            ("clinic-spinning-ward",  "Spinning Ward Clinic",   "clinic-spinning-ward", "clinic",   "spin-ward-care",       None,                int(25 * sc), int(14 * sc), 54, False, "ceres-credit", 20000, 10),
            ("deck-housing",          "Old Company Decks",      "old-company-decks-3",  "housing",  "station-stewardship",  None,                27,           4,            36, False, "usna-finance", 40000, 30),
            ("ring-housing",          "Ring Housing Trust",     "middle-rings-plaza",   "housing",  "station-stewardship",  None,                int(80 * sc), int(45 * sc), 44, False, "ceres-credit",  8000,  6),
            ("emeka-bots",            "Emeka Bot Rentals",      "old-company-decks-1",  "bots",     "bot-maintenance",      "emeka-sorensen",    27,           2,            50, False, "ceres-credit",  6000, 30),
            ("amara-couriers",        "Amara Couriers",         "docks-concourse",      "courier",  "courier-craft",        "amara-ndiaye",      20,           2,            40, False, "ceres-credit",  3000, 25),
            ("salvage-second-thought","Second Thought Salvage", "berths-north",         "salvage",  "vacuum-operations",    "sanaa-haddad",      21,           2,            50, False, "ceres-credit", 12000, 40),
            ("shipping-lines",        "Ceres Shipping Lines",   "berths-north",         "shipping", "zero-g-rigging",       None,                30,           4,            48, False, "usna-finance", 25000, 45),
            ("ceres-credit",          "Ceres Credit Union",     "docks-concourse",      "credit",   "manifest-and-ledger",  None,                17,           4,            52, False, "ceres-credit",  6000, 20),
            ("usna-finance",          "USNA Finance Branch",    "port-office",          "usna",     "brokerage-and-escrow", None,                16,           4,            58, False, "usna-finance",  4000, 20),
        ]
        # Scale total firm cash to ~4,000M (+ Council 500M) and total firm debt to ~4,800M (+ Council 600M) at 1.5M!
        for eid, name, place, kind, skill, owner, tgt, mn, wage, meal, bid, k_ps, oh_ps in emp_defs:
            is_bank = kind in ("credit", "usna")
            # Operating cash sized cleanly to ~40-50 days payroll + overhead (no 42M tiny shops!)
            if is_bank:
                cash = 0
                debt = 0
            elif kind == "council":
                cash = int(500_000_000 * pop_ratio)
                debt = int(600_000_000 * pop_ratio)
            elif kind == "refinery":
                cash = int(950_000_000 * pop_ratio)
                debt = int(1_150_000_000 * pop_ratio)
            elif kind == "power":
                cash = int(600_000_000 * pop_ratio)
                debt = int(780_000_000 * pop_ratio)
            elif kind == "vats":
                cash = int(520_000_000 * pop_ratio)
                debt = int(600_000_000 * pop_ratio)
            elif kind == "yard":
                cash = int(640_000_000 * pop_ratio)
                debt = int(750_000_000 * pop_ratio)
            elif kind == "ring-housing" or eid == "ring-housing":
                cash = int(460_000_000 * pop_ratio)
                debt = int(520_000_000 * pop_ratio)
            elif kind == "port":
                cash = int(310_000_000 * pop_ratio)
                debt = int(360_000_000 * pop_ratio)
            elif kind == "clinic":
                cash = int(280_000_000 * pop_ratio)
                debt = int(340_000_000 * pop_ratio)
            elif kind == "hiring":
                cash = int(190_000_000 * pop_ratio)
                debt = int(240_000_000 * pop_ratio)
            elif kind == "air":
                cash = int(50_000_000 * pop_ratio)
                debt = int(60_000_000 * pop_ratio)
            else:
                cash = max(35_000, tgt * (wage + oh_ps) * 45)
                debt = max(0, tgt * wage * 20)
            fk = max(50_000, tgt * k_ps)
            oh = max(40, tgt * oh_ps)
            dep_day = max(1, fk // (13 * 365))  # ~7.7%/yr depreciation
            self.employers[eid] = Employer(
                id=eid, name=name, place=place, kind=kind, skill_id=skill, owner_id=owner,
                cash=cash, wage=wage, base_wage=wage, target_staff=max(mn, tgt), min_staff=max(1, mn),
                staff=0, status="open", includes_meal=meal,
                earth_owned_pct=FIRM_OWNERS.get(eid, {}).get("earth", 0),
                bank_id=bid, debt=debt, fixed_capital=fk,
                overhead_per_day=oh, depreciation_per_day=dep_day,
                markup_bps=1800, peak_markup_bps=1800,
                vital=(eid in VITAL_FIRMS), is_bank=is_bank,
            )
            self.owners[eid] = dict(FIRM_OWNERS.get(eid, {"families": 100}))

        # 4. Ships (6 named ships — separate from the ~2,107 unnamed bulk water tankers)
        epoch_dt = _parse_iso(CONTENT_SHIP_EPOCH)
        for sdef in self.content.ships.values():
            raw_min = int((_parse_iso(sdef.next_departure) - epoch_dt).total_seconds() // 60)
            cyc_min = sdef.cycle_days * MINUTES_PER_DAY
            dep_offset = max(MINUTES_PER_DAY, raw_min % cyc_min) if cyc_min > 0 else 7 * MINUTES_PER_DAY
            self.ships[sdef.id] = Ship(
                id=sdef.id, name=sdef.name, kind=sdef.kind, berth=sdef.berth, yard=sdef.yard,
                route=sdef.route, state="docked", cycle_days=sdef.cycle_days,
                voyage_days=sdef.voyage_days, dock_stay_days=sdef.dock_stay_days,
                next_depart_min=dep_offset, state_until_min=dep_offset,
                last_depart_min=0, arrive_min=None,
            )

        # Map resident_id -> ship_id from ShipDef.crew
        crew_ship: dict[str, str] = {}
        for sdef in self.content.ships.values():
            for _role, pid in sdef.crew:
                if pid:
                    crew_ship[pid] = sdef.id

        # 5. Written residents (29) + generated individuals up to `indiv_count`
        sh_indiv = 0
        for rdef in self.content.residents:
            emp_id = WRITTEN_JOB_EMPLOYER.get(rdef.id)
            emp = self.employers.get(emp_id) if emp_id else None
            home = rdef.home if rdef.home in self.places else "inner-rings-commons"
            ship_id = crew_ship.get(rdef.id)
            if ship_id and rdef.id not in self.ships[ship_id].crew_ids:
                self.ships[ship_id].crew_ids.append(rdef.id)
            amb = WRITTEN_AMBITIONS.get(rdef.id, "steady-living")
            bid = "usna-finance" if (sum(ord(ch) for ch in rdef.id) % 10 < 3) else "ceres-credit"
            money = max(0, int(rdef.money))
            person = Person(
                id=rdef.id, name=rdef.name, age=rdef.age, written=True,
                home=home, place=home, to=None, depart_min=0, arrive_min=None,
                doing="sleep", employer=emp.id if emp else None,
                money=money, deposit=0,  # ALL liquid money sits at `bid` (exact single deposit)
                skills={s: 420 for s in rdef.skills},
                ties=[[t[0], t[1], t[2]] for t in rdef.relationships],
                ambition=amb, health=92, fed_today=0, seeking=(emp is None),
                job_title=rdef.job_title, wage=emp.wage if emp else 0,
                routine=Routine(
                    days_mask=0b0111111, work_start_hour=8, work_end_hour=16,
                    sleep_start_hour=22, sleep_end_hour=6,
                    work_place=emp.place if emp else None, home_place=home,
                ),
                ship_id=ship_id,
                owns_bot=(rdef.id == "emeka-sorensen"),
                bank_id=bid,
                debt=0,
                on_drugs=(rdef.age >= 50 or money >= 4000),
                drug_coverage=1.0,
            )
            self.people[person.id] = person
            if emp:
                emp.staff += 1

        # Generated individuals
        home_choices = list(HOUSING_LADDER)
        home_weights = (44, 28, 20, 8)
        emp_pool = [
            ("occator-refinery", 11), ("ceres-power", 6), ("ishaan-air-plant", 6),
            ("ceres-vats", 14), ("repair-yard", 10), ("port-office", 7),
            ("hiring-hall", 12), ("ceres-council", 5), ("clinic-spinning-ward", 5),
            ("ring-housing", 16), (None, 8),
        ]
        emp_ids = [x[0] for x in emp_pool]
        emp_w = [x[1] for x in emp_pool]
        skill_ids = list(self.content.skills.keys())

        for i in range(len(self.people), indiv_count):
            pid = f"res-{i + 1:04d}"
            name = generate_name(self.rng)
            age = generate_age(self.rng)
            home = self.rng.choices(home_choices, weights=home_weights, k=1)[0]
            eid = self.rng.choices(emp_ids, weights=emp_w, k=1)[0]
            emp = self.employers[eid] if eid else None
            amb = generate_ambition(self.rng)
            base_cash = 1400 if home == "outer-rings-terrace" else (800 if home == "middle-rings-plaza" else 420)
            base_dep = 2600 if home == "outer-rings-terrace" else (900 if home == "middle-rings-plaza" else 300)
            bid = "usna-finance" if (i % 10 < 3) else "ceres-credit"
            skills = {}
            if emp and emp.skill_id:
                skills[emp.skill_id] = self.rng.randint(240, 620)
            else:
                skills[self.rng.choice(skill_ids)] = self.rng.randint(150, 420)
            debt = 0 if home == "outer-rings-terrace" else (420 if self.rng.random() < 0.45 else 0)
            person = Person(
                id=pid, name=name, age=age, written=False,
                home=home, place=home, to=None, depart_min=0, arrive_min=None,
                doing="sleep", employer=emp.id if emp else None,
                money=base_cash + self.rng.randint(-120, 240),
                deposit=base_dep + self.rng.randint(0, 300),
                skills=skills, ties=[], ambition=amb,
                health=self.rng.randint(78, 100), fed_today=0,
                seeking=(emp is None), job_title=f"{emp.name} staff" if emp else None,
                wage=emp.wage if emp else 0,
                routine=Routine(
                    days_mask=0b0111111, work_start_hour=8, work_end_hour=16,
                    sleep_start_hour=22, sleep_end_hour=6,
                    work_place=emp.place if emp else None, home_place=home,
                ),
                bank_id=bid,
                debt=debt,
                on_drugs=(home == "outer-rings-terrace" and age >= 40),
                drug_coverage=1.0,
            )
            self.people[pid] = person
            if emp:
                emp.staff += 1

        # 6. Cohorts holding the remaining ~1,495,000 residents + all 60,000 founding shares
        group_pop = max(0, self.total_population - len(self.people))
        sh_target = max(0, TOTAL_SHARES - sh_indiv)
        self.cohorts = build_cohorts(group_pop, sh_target, self.rng)
        for c in self.cohorts.values():
            eid = TRADE_TO_EMPLOYER.get(c.trade)
            if eid and eid in self.employers:
                self.employers[eid].staff += c.employed

        # Ensure every non-bank employer's target_staff matches its actual starting pool
        for e in self.employers.values():
            if not e.is_bank:
                e.target_staff = max(e.min_staff, e.staff)

        # 7. Exact Bank initialization from actual non-bank deposits & loans!
        # (Guarantees zero-error SFC double entry from tick 0!)
        dep_by_bank = {"ceres-credit": 0, "usna-finance": 0}
        loan_by_bank = {"ceres-credit": 0, "usna-finance": 0}
        for p in self.people.values():
            dep_by_bank[p.bank_id] += p.money + p.deposit
            loan_by_bank[p.bank_id] += p.debt
        for c in self.cohorts.values():
            dep_by_bank[c.bank_id] += c.money + c.deposit
            loan_by_bank[c.bank_id] += c.debt
        for e in self.employers.values():
            if not e.is_bank:
                dep_by_bank[e.bank_id] += e.cash
                loan_by_bank[e.bank_id] += e.debt

        tot_dep = dep_by_bank["ceres-credit"] + dep_by_bank["usna-finance"]
        tot_loan = loan_by_bank["ceres-credit"] + loan_by_bank["usna-finance"]
        self.banks = init_banks(tot_dep, tot_loan)
        # Reconcile exact per-bank deposit & loan totals to match real holders identically
        for bid in ("ceres-credit", "usna-finance"):
            b = self.banks[bid]
            b.deposits = dep_by_bank[bid]
            b.loans = loan_by_bank[bid]
            b.ext_reserves = (b.deposits * (220 if bid == "ceres-credit" else 238)) // 1000
            b.fixed_capital = max(5_000, (b.deposits * (19 if bid == "ceres-credit" else 22)) // 1000)
            b.equity = b.fixed_capital + b.loans + b.ext_reserves - b.deposits
            b.check_balance()

        rext_total = self.banks["ceres-credit"].ext_reserves + self.banks["usna-finance"].ext_reserves
        self.partners = init_partners(rext_total)
        self.initial_rext = rext_total
        self.initial_deposits = tot_dep
        self.initial_loans = tot_loan
        self.usna_finance_start_share = round(self.banks["usna-finance"].deposits / max(1, tot_dep), 4)

        # 8. Founding shares registry (exact 60,000 certificates) & Water Agreement (2151-2181)
        self.shares = ShareRegistry.from_cohorts(self.cohorts, TOTAL_SHARES)
        yearly_quota = int(100_000_000 * pop_ratio)  # 100M t/yr at 1.5M pop
        self.water_contract = WaterContract(
            id="water-agreement-2151",
            seller="occator-refinery",
            buyer="earth",
            yearly_quota=yearly_quota,
            fixed_price=18,
            start_day=-30 * 365,
            end_day=365,  # 2181-08-14
            active=True,
        )

        # Apply optional initial cutoffs
        if self.cut_off_earth_day == 0:
            self.cut_off_partner("earth")
        if self.cut_off_mars_day == 0:
            self.cut_off_partner("mars")
        if self.cut_off_belt_day == 0:
            self.cut_off_partner("belt")

        self._emit(
            "opening", "ceres-council", [], ["ceres-council", "ceres-credit", "usna-finance"],
            f"Ceres opens 2180-08-14 with {self.total_population:,} residents, "
            f"{self.usna_finance_start_share:.0%} USNA finance share, and 100M t/yr Water Agreement expiring 2181-08-14.",
        )

    def _pick_tracked_residents(self) -> None:
        preferred = ["tunde-bhatt", "wanjiru-lindqvist", "emeka-sorensen", "adaeze-rao", "ishaan-okafor"]
        self.tracked_ids = [pid for pid in preferred if pid in self.people]
        for pid in self.tracked_ids:
            self.tracked_logs[pid] = []

    # ------------------------------------------------------------------
    # Partner Cutoff API
    # ------------------------------------------------------------------
    def cut_off_partner(self, partner_id: str) -> None:
        p = self.partners.get(partner_id)
        if not p or p.cut_off:
            return
        p.cut_off = True
        p.cut_off_day = self.day
        self._emit(
            "trade", "port-office", [], ["port-office", "occator-refinery"],
            f"Trade and clearing with {p.name} halted.",
        )

    def restore_partner(self, partner_id: str) -> None:
        p = self.partners.get(partner_id)
        if not p or not p.cut_off:
            return
        p.cut_off = False
        self._emit(
            "trade", "port-office", [], ["port-office", "occator-refinery"],
            f"Trade and clearing with {p.name} reopened.",
        )

    # ------------------------------------------------------------------
    # Exact SFC Double-Entry Money & Credit Primitives
    # ------------------------------------------------------------------
    def _is_partner(self, acct: str) -> bool:
        return acct in self.partners

    def _is_bank(self, acct: str) -> bool:
        return acct in self.banks

    def _acct_bank_id(self, acct: str) -> str:
        if acct in self.banks:
            return acct
        if acct.startswith("cohort:"):
            return self.cohorts[acct[7:]].bank_id
        if acct in self.people:
            return self.people[acct].bank_id
        if acct in self.employers:
            return self.employers[acct].bank_id
        return "ceres-credit"

    def _get_spendable(self, acct: str) -> int:
        if acct in self.banks:
            return max(0, self.banks[acct].equity)
        if acct.startswith("cohort:"):
            c = self.cohorts.get(acct[7:])
            return c.money if c else 0
        if acct in self.people:
            return self.people[acct].money
        if acct in self.employers:
            return self.employers[acct].cash
        return 0

    def _adjust_deposit_field(self, acct: str, delta: int) -> None:
        if acct.startswith("cohort:"):
            self.cohorts[acct[7:]].money += delta
        elif acct in self.people:
            self.people[acct].money += delta
        elif acct in self.employers:
            self.employers[acct].cash += delta

    def _transfer(self, payer: str, payee: str, amount: int, reason: str, allow_overdraft: bool = False) -> int:
        """Atomic double-entry transfer across domestic depositors, banks, and external partners."""
        if amount <= 0 or payer == payee:
            return 0
        payer_is_part = payer in self.partners
        payee_is_part = payee in self.partners
        payer_is_bank = payer in self.banks
        payee_is_bank = payee in self.banks

        # Partner-to-partner multilateral clearing
        if payer_is_part and payee_is_part:
            self.partners[payer].clearing_balance -= amount
            self.partners[payee].clearing_balance += amount
            self.ledger_by_reason[reason] = self.ledger_by_reason.get(reason, 0) + amount
            return amount

        # Determine deliverable amount
        if payer_is_part:
            amt = amount
        elif payer_is_bank:
            amt = amount if allow_overdraft else min(amount, max(0, self.banks[payer].equity))
        else:
            avail = self._get_spendable(payer)
            amt = amount if allow_overdraft else min(amount, max(0, avail))
        if amt <= 0:
            return 0

        # Execute exact double entry
        if payer_is_part:
            # Partner -> Ceres non-bank or bank
            self.partners[payer].clearing_balance -= amt
            pb = self._acct_bank_id(payee)
            self.banks[pb].ext_reserves += amt
            if payee_is_bank:
                self.banks[pb].equity += amt
            else:
                self._adjust_deposit_field(payee, amt)
                self.banks[pb].deposits += amt
            self.money_in += amt
            self.money_in_month += amt
        elif payee_is_part:
            # Ceres non-bank or bank -> Partner
            pb = self._acct_bank_id(payer)
            if payer_is_bank:
                self.banks[pb].equity -= amt
            else:
                self._adjust_deposit_field(payer, -amt)
                self.banks[pb].deposits -= amt
            self.banks[pb].ext_reserves -= amt
            self.partners[payee].clearing_balance += amt
            self.money_out += amt
            self.money_out_month += amt
        else:
            # Purely domestic (non-bank <-> non-bank, bank <-> non-bank, bank <-> bank)
            b_pay = self._acct_bank_id(payer)
            b_rec = self._acct_bank_id(payee)
            if payer_is_bank:
                self.banks[b_pay].equity -= amt
            else:
                self._adjust_deposit_field(payer, -amt)
                self.banks[b_pay].deposits -= amt
            if payee_is_bank:
                self.banks[b_rec].equity += amt
            else:
                self._adjust_deposit_field(payee, amt)
                self.banks[b_rec].deposits += amt
            if b_pay != b_rec:
                self.banks[b_pay].ext_reserves -= amt
                self.banks[b_rec].ext_reserves += amt

        self.ledger_by_reason[reason] = self.ledger_by_reason.get(reason, 0) + amt
        return amt

    def _issue_loan(self, bank_id: str, borrower: str, amount: int) -> int:
        """Endogenous money creation: +Loan asset on bank, +Debt & +Deposit on borrower."""
        if amount <= 0:
            return 0
        bank = self.banks[bank_id]
        b_dep = self._acct_bank_id(borrower)
        bank.loans += amount
        bank.loans_issued_total += amount
        self.credit_created_total += amount
        if borrower.startswith("cohort:"):
            c = self.cohorts[borrower[7:]]
            c.debt += amount
            c.money += amount
        elif borrower in self.people:
            p = self.people[borrower]
            p.debt += amount
            p.money += amount
        elif borrower in self.employers:
            e = self.employers[borrower]
            e.debt += amount
            e.cash += amount
        self.banks[b_dep].deposits += amount
        if bank_id != b_dep:
            bank.ext_reserves -= amount
            self.banks[b_dep].ext_reserves += amount
        self.ledger_by_reason["loan-principal"] = self.ledger_by_reason.get("loan-principal", 0) + amount
        return amount

    def _repay_loan_principal(self, borrower: str, bank_id: str, amount: int, allow_savings: bool = False) -> int:
        """Endogenous money destruction: -Deposit & -Debt on borrower, -Loan asset on bank."""
        if amount <= 0:
            return 0
        if borrower.startswith("cohort:"):
            obj = self.cohorts[borrower[7:]]
            debt = obj.debt
            if allow_savings and obj.money < min(amount, debt) and obj.deposit > 0:
                pull = min(obj.deposit, min(amount, debt) - obj.money)
                obj.deposit -= pull
                obj.money += pull
            avail = max(0, obj.money)
        elif borrower in self.people:
            obj = self.people[borrower]
            debt = obj.debt
            if allow_savings and obj.money < min(amount, debt) and obj.deposit > 0:
                pull = min(obj.deposit, min(amount, debt) - obj.money)
                obj.deposit -= pull
                obj.money += pull
            avail = max(0, obj.money)
        elif borrower in self.employers:
            obj = self.employers[borrower]
            debt = obj.debt
            avail = max(0, obj.cash)
        else:
            return 0
        paid = min(amount, debt, avail)
        if paid <= 0:
            return 0
        bank = self.banks[bank_id]
        b_dep = self._acct_bank_id(borrower)
        if borrower in self.employers:
            self.employers[borrower].cash -= paid
            self.employers[borrower].debt -= paid
        else:
            obj.money -= paid
            obj.debt -= paid
        self.banks[b_dep].deposits -= paid
        bank.loans -= paid
        bank.loans_repaid_total += paid
        self.credit_repaid_total += paid
        if b_dep != bank_id:
            self.banks[b_dep].ext_reserves -= paid
            bank.ext_reserves += paid
        self.ledger_by_reason["loan-repayment"] = self.ledger_by_reason.get("loan-repayment", 0) + paid
        return paid

    def _write_off_loan(self, borrower: str, bank_id: str, amount: int) -> int:
        """Non-cash balance-sheet write-off: -Loan & -Equity on bank, -Debt on borrower."""
        if amount <= 0:
            return 0
        if borrower.startswith("cohort:"):
            debt = self.cohorts[borrower[7:]].debt
        elif borrower in self.people:
            debt = self.people[borrower].debt
        elif borrower in self.employers:
            debt = self.employers[borrower].debt
        else:
            return 0
        bank = self.banks[bank_id]
        wo = min(amount, debt, bank.loans)
        if wo <= 0:
            return 0
        if borrower.startswith("cohort:"):
            self.cohorts[borrower[7:]].debt -= wo
        elif borrower in self.people:
            self.people[borrower].debt -= wo
        elif borrower in self.employers:
            self.employers[borrower].debt -= wo
        bank.loans -= wo
        bank.equity -= wo
        bank.writeoffs_total += wo
        bank.writeoffs_year += wo
        bank.defaults_count += 1
        self.defaults_total += 1
        self.defaults_month += 1
        return wo

    def _consume_good(self, good_id: str, qty: int) -> int:
        if qty <= 0:
            return 0
        g = self.goods[good_id]
        if g.stock >= qty:
            g.stock -= qty
            g.used_today += qty
            g.consumed_total += qty
            return qty
        got = g.stock
        g.stock = 0
        g.used_today += got
        g.consumed_total += got
        g.shortage_today = True
        return got

    def _produce_good(self, good_id: str, qty: int) -> int:
        if qty <= 0:
            return 0
        g = self.goods[good_id]
        g.stock += qty
        g.made_today += qty
        g.produced_total += qty
        return qty

    def _total_internal_money(self) -> int:
        return (
            sum(p.money + p.deposit for p in self.people.values())
            + sum(c.money + c.deposit for c in self.cohorts.values())
            + sum(e.cash for e in self.employers.values() if not e.is_bank)
        )

    def _total_loans(self) -> int:
        return (
            sum(p.debt for p in self.people.values())
            + sum(c.debt for c in self.cohorts.values())
            + sum(e.debt for e in self.employers.values() if not e.is_bank)
        )

    def _ensure_cohort(
        self, ring: str, trade: str, age_band: str, means_band: str, shareholder: bool,
        serious: bool = False, bank_id: str | None = None,
    ) -> Cohort:
        cid = cohort_key(ring, trade, age_band, means_band, shareholder)
        c = self.cohorts.get(cid)
        if c is not None:
            return c
        bid = bank_id or ("usna-finance" if (sum(ord(ch) for ch in cid) % 10 < 3) else "ceres-credit")
        eid = TRADE_TO_EMPLOYER.get(trade)
        wage = self.employers[eid].wage if (eid and eid in self.employers) else 0
        c = Cohort(
            id=cid, ring=ring, trade=trade, age_band=age_band, means_band=means_band,
            shareholder=shareholder, count=0, employed=0, money=0, deposit=0,
            shares=0, serious=serious, rent_per_day=RENT_BY_RING.get(ring, 17),
            wage_per_day=wage, bank_id=bid, debt=0,
            on_drugs=(shareholder or means_band == "wealthy" or (ring == "outer" and age_band in ("mid", "old"))),
            drug_coverage=1.0,
        )
        self.cohorts[cid] = c
        return c

    def _move_cohort_people(
        self, src: Cohort, dst: Cohort, n: int, transfer_shares: bool = False,
        new_serious: bool | None = None,
    ) -> int:
        if n <= 0 or src.count <= 0 or src.id == dst.id:
            return 0
        take = min(n, src.count)
        m_share = (src.money * take) // src.count
        d_share = (src.deposit * take) // src.count
        debt_share = (src.debt * take) // src.count
        emp_share = (src.employed * take) // src.count

        # Move money & debt between banks cleanly if cohort bank_ids differ!
        if src.bank_id != dst.bank_id:
            sb = self.banks[src.bank_id]
            db = self.banks[dst.bank_id]
            dep_move = m_share + d_share
            sb.deposits -= dep_move
            db.deposits += dep_move
            sb.ext_reserves -= dep_move
            db.ext_reserves += dep_move
            if debt_share > 0:
                sb.loans -= debt_move if False else debt_share
                db.loans += debt_share
                sb.ext_reserves += debt_share
                db.ext_reserves -= debt_share

        src.count -= take
        src.employed = max(0, src.employed - emp_share)
        src.money -= m_share
        src.deposit -= d_share
        src.debt -= debt_share

        dst.count += take
        if dst.trade != "unemployed":
            dst.employed += take
        dst.money += m_share
        dst.deposit += d_share
        dst.debt += debt_share
        # Blend drug coverage by headcount
        if dst.count > 0:
            dst.drug_coverage = ((dst.count - take) * dst.drug_coverage + take * src.drug_coverage) / dst.count

        if transfer_shares and src.shares > 0:
            sh_take = min(take, src.shares) if take < src.count + take else src.shares
            if sh_take > 0:
                moved = self.shares.transfer_some(src.account_id, dst.account_id, sh_take, clear_proxy=False, new_serious=new_serious)
                src.shares -= moved
                dst.shares += moved
        return take

    # ------------------------------------------------------------------
    # Exact SFC & Mass Balance Invariants
    # ------------------------------------------------------------------
    def check_invariants(self) -> None:
        # 1. Exact bank deposit & loan matching per bank
        for bid in ("ceres-credit", "usna-finance"):
            dep = 0
            ln = 0
            for p in self.people.values():
                if p.bank_id == bid:
                    dep += p.money + p.deposit
                    ln += p.debt
            for c in self.cohorts.values():
                if c.bank_id == bid:
                    dep += c.money + c.deposit
                    ln += c.debt
            for e in self.employers.values():
                if not e.is_bank and e.bank_id == bid:
                    dep += e.cash
                    ln += e.debt
            b = self.banks[bid]
            if dep != b.deposits:
                raise AssertionError(f"Bank {bid} deposits mismatch: holders={dep} bank={b.deposits}")
            if ln != b.loans:
                raise AssertionError(f"Bank {bid} loans mismatch: borrowers={ln} bank={b.loans}")
            b.check_balance()

        # 2. External clearing triangle sums to exact 0
        rext_tot = self.banks["ceres-credit"].ext_reserves + self.banks["usna-finance"].ext_reserves
        part_tot = sum(p.clearing_balance for p in self.partners.values())
        if rext_tot + part_tot != 0:
            raise AssertionError(f"External clearing broken: R_ext({rext_tot}) + partners({part_tot}) = {rext_tot + part_tot}")
        if rext_tot != self.initial_rext + self.money_in - self.money_out:
            raise AssertionError(
                f"R_ext flow mismatch: {rext_tot} != init({self.initial_rext}) + in({self.money_in}) - out({self.money_out})"
            )

        # 3. Non-negative balances & exact population
        for p in self.people.values():
            if p.money < 0 or p.deposit < 0 or p.debt < 0:
                raise AssertionError(f"Negative balance for {p.id}: m={p.money} d={p.deposit} debt={p.debt}")
        for c in self.cohorts.values():
            if c.count < 0 or c.money < 0 or c.deposit < 0 or c.debt < 0 or c.shares < 0:
                raise AssertionError(f"Negative cohort {c.id}")
        pop = len(self.people) + sum(c.count for c in self.cohorts.values())
        if pop != self.expected_population:
            raise AssertionError(f"Population mismatch: {pop} != {self.expected_population}")

        # 4. Exact goods & Goods-in-Transit mass balance
        git_by_good: dict[str, int] = {}
        for cg in self.cargo_in_transit:
            if cg.direction == "import":
                git_by_good[cg.good] = git_by_good.get(cg.good, 0) + cg.qty
        for gid, g in self.goods.items():
            if g.stock < 0:
                raise AssertionError(f"Negative stock for {gid}: {g.stock}")
            git_q = git_by_good.get(gid, 0)
            if git_q != g.in_transit_in:
                raise AssertionError(f"GIT mismatch for {gid}: manifests={git_q} field={g.in_transit_in}")
            lhs = g.stock + g.in_transit_in
            rhs = g.start_stock + g.produced_total + g.ordered_import_total - g.consumed_total - g.shipped_export_total
            if lhs != rhs:
                raise AssertionError(f"Mass balance broken for {gid}: lhs={lhs} rhs={rhs}")

        # 5. Exact 60,000 founding shares
        self.shares.check_invariants(TOTAL_SHARES)

    # ------------------------------------------------------------------
    # Events, Choices & Lazy Promotion
    # ------------------------------------------------------------------
    def _current_iso(self) -> str:
        return _format_iso(self.start_dt + timedelta(minutes=self.sim_minutes))

    def _emit(self, kind: str, place: str, people: list[str], employers: list[str], text: str) -> None:
        self.event_seq += 1
        self.total_events += 1
        clean = " ".join(text.split())
        self.events.append({
            "seq": self.event_seq, "time": self._current_iso(), "kind": kind,
            "place": place, "people": people, "employers": employers, "text": clean,
        })

    def _note_choice(self, p: Person, reason: str, tag: str = "") -> None:
        p.choices.append([self.day, reason])
        if len(p.choices) > MAX_CHOICES_PER_PERSON:
            del p.choices[0]
        if p.id in self.tracked_logs and tag != "owner-draw" and len(self.tracked_logs[p.id]) < 24:
            self.tracked_logs[p.id].append(f"Day {self.day}: {reason}")

    def promote_from_cohort(self, cohort_id: str, person_id: str) -> Person | None:
        if person_id in self.people:
            return self.people[person_id]
        c = self.cohorts.get(cohort_id)
        if not c or c.count <= 0:
            return None
        money = c.money // c.count
        dep = c.deposit // c.count
        debt = c.debt // c.count
        c.money -= money
        c.deposit -= dep
        c.debt -= debt
        c.count -= 1
        if c.employed > 0:
            c.employed = max(0, c.employed - 1)
        got_share = 0
        if c.shares > 0:
            cert = self.shares.split_out_one(c.account_id, person_id)
            if cert is not None:
                c.shares -= 1
                got_share = 1
        home = RING_HOME_PLACE.get(c.ring, "inner-rings-commons")
        eid = TRADE_TO_EMPLOYER.get(c.trade)
        emp = self.employers.get(eid) if eid else None
        p = Person(
            id=person_id, name=generate_name(self.rng), age=age_for_band(c.age_band, self.rng),
            written=False, home=home, place=home, to=None, depart_min=0, arrive_min=None,
            doing="sleep", employer=emp.id if emp else None, money=money, deposit=dep,
            skills={TRADE_TO_SKILL.get(c.trade, "cargo-handling"): self.rng.randint(220, 560)},
            ties=[], ambition=generate_ambition(self.rng), health=88, fed_today=0,
            seeking=(emp is None), job_title=f"{emp.name} staff" if emp else None,
            wage=emp.wage if emp else c.wage_per_day,
            routine=Routine(0b0111111, 8, 16, 22, 6, emp.place if emp else None, home),
            bank_id=c.bank_id, debt=debt, on_drugs=c.on_drugs, drug_coverage=c.drug_coverage,
        )
        self.people[person_id] = p
        if got_share:
            self._note_choice(p, "Carries a founding share certificate inherited from family.")
        return p

    # ------------------------------------------------------------------
    # Time Advancement (Step-Invariant)
    # ------------------------------------------------------------------
    def advance(self, minutes: int) -> None:
        if minutes < 0:
            raise ValueError("minutes must be non-negative")
        if minutes == 0:
            return
        t0 = time.perf_counter()
        self._adv_t0 = t0
        try:
            target = self.sim_minutes + int(minutes)
            while self.sim_minutes < target:
                next_hour = ((self.sim_minutes // 60) + 1) * 60
                self.sim_minutes = min(target, next_hour)
                if self.sim_minutes % 60 == 0:
                    self._on_hour_boundary(self.sim_minutes)
        finally:
            self.cpu_seconds += time.perf_counter() - t0
            self._adv_t0 = None

    def _elapsed_cpu_so_far(self) -> float:
        return self.cpu_seconds + (time.perf_counter() - self._adv_t0 if self._adv_t0 is not None else 0.0)

    def _on_hour_boundary(self, total_min: int) -> None:
        dt = self.start_dt + timedelta(minutes=total_min)
        hour, dow = dt.hour, dt.weekday()
        self._tick_ships(total_min)
        self._tick_people_positions(total_min, hour, dow)
        if hour == 0:
            self.day += 1
            self._tick_day(dow)

    def _is_place_open(self, place_id: str, minute_of_day: int, dow: int) -> bool:
        pl = self.places.get(place_id)
        return True if not pl else bool((pl.open_days & (1 << dow)) and pl.open_from <= minute_of_day < pl.open_to)

    def _tick_people_positions(self, total_min: int, hour: int, dow: int) -> None:
        mod = hour * 60
        for p in self.people.values():
            if p.doing == "away":
                continue
            if p.to is not None and p.arrive_min is not None:
                if total_min >= p.arrive_min:
                    p.place, p.to, p.arrive_min = p.to, None, None
                else:
                    continue
            if p.sick_days > 0:
                target, doing = p.home, "sick"
            elif p.training_days_left > 0 and 8 <= hour < 14:
                target = SKILL_EMPLOYER.get(p.training_skill or "", p.home)
                if target in self.employers:
                    target = self.employers[target].place
                doing = "train"
            elif p.routine.sleep_start_hour <= hour or hour < p.routine.sleep_end_hour:
                target, doing = p.home, "sleep"
            elif (p.routine.days_mask & (1 << dow)) and p.routine.work_place and p.routine.work_start_hour <= hour < p.routine.work_end_hour:
                target, doing = p.routine.work_place, "work"
            else:
                target = "docks-concourse" if (hour % 2 == 0 and self._is_place_open("docks-concourse", mod, dow)) else p.home
                doing = "leisure"
            if p.place != target:
                p.to, p.depart_min, p.arrive_min, p.doing = target, total_min, total_min + 20, "travel"
            else:
                p.doing = doing

    def _tick_ships(self, total_min: int) -> None:
        for sh in self.ships.values():
            if total_min < sh.state_until_min:
                continue
            if sh.state == "docked":
                self._depart_ship(sh, total_min)
            elif sh.state == "outbound":
                sh.state = "away"
                delay = self._check_ship_delay(sh, inbound=True)
                sh.state_until_min = total_min + max(1, (sh.voyage_days // 2 + delay)) * MINUTES_PER_DAY
                sh.arrive_min = sh.state_until_min
            elif sh.state in ("away", "inbound"):
                self._arrive_ship(sh, total_min)

    def _check_ship_delay(self, sh: Ship, inbound: bool) -> int:
        if self.rng.random() < (0.14 if inbound else 0.12):
            d = self.rng.randint(2, 7)
            sh.delayed_days += d
            self.ship_delay_days_total += d
            return d
        return 0

    def _depart_ship(self, sh: Ship, total_min: int) -> None:
        sh.state = "outbound"
        sh.last_depart_min = total_min
        delay = self._check_ship_delay(sh, inbound=False)
        sh.state_until_min = total_min + max(1, (sh.voyage_days // 2 + delay)) * MINUTES_PER_DAY
        sh.arrive_min = sh.state_until_min + max(1, sh.voyage_days // 2) * MINUTES_PER_DAY
        if sh.kind == "independent" and sh.voyages_done % 3 == 0:
            self._emit("ship", sh.berth, [], ["port-office"], f"{sh.name} cleared berths on a {sh.voyage_days}-day Belt run.")
        for pid in sh.crew_ids:
            p = self.people.get(pid)
            if p:
                p.doing, p.place, p.to, p.arrive_min = "away", sh.berth, None, sh.arrive_min

    def _arrive_ship(self, sh: Ship, total_min: int) -> None:
        sh.state = "docked"
        sh.voyages_done += 1
        sh.state_until_min = total_min + sh.dock_stay_days * MINUTES_PER_DAY
        sh.next_depart_min = sh.state_until_min
        sh.arrive_min = None
        for pid in sh.crew_ids:
            p = self.people.get(pid)
            if p:
                p.doing, p.place, p.to, p.arrive_min = "leisure", sh.berth, None, None
        # Named ship berth fee paid from Mars/Belt/Earth clearing
        if not self.partners["earth"].cut_off and sh.id in ("cinnabar-express", "veridian-loop"):
            self._transfer("earth", "port-office", 850, "berth-fee")
        if sh.id == "second-thought" and not self.partners["belt"].cut_off:
            salv = self.rng.randint(18, 45)
            self._produce_good("parts", salv)
            if sh.voyages_done % 2 == 0:
                self._emit("salvage", sh.berth, [], ["salvage-second-thought"], f"{sh.name} returned with {salv} salvaged parts.")

    # ------------------------------------------------------------------
    # Daily SFC Loop
    # ------------------------------------------------------------------
    def _is_ice_export_paused(self) -> bool:
        return bool(self.ice_pause_range and self.ice_pause_range[0] <= self.day <= self.ice_pause_range[1])

    def _is_half_power(self) -> bool:
        return bool(self.half_power_range and self.half_power_range[0] <= self.day <= self.half_power_range[1])

    def _tick_day(self, dow: int) -> None:
        # Optional scheduled cutoffs
        if self.cut_off_earth_day is not None and self.day == self.cut_off_earth_day:
            self.cut_off_partner("earth")
        if self.cut_off_mars_day is not None and self.day == self.cut_off_mars_day:
            self.cut_off_partner("mars")
        if self.cut_off_belt_day is not None and self.day == self.cut_off_belt_day:
            self.cut_off_partner("belt")

        # Water Agreement expiry / renewal on 2181-08-14 (day 365)
        if self.water_contract and self.water_contract.active and self.day >= self.water_contract.end_day:
            if self.renew_water_agreement and not self.partners["earth"].cut_off:
                self.water_contract.end_day += 10 * 365
                self.water_contract.renewed = True
                self.water_contract.called_this_year = 0
                self._emit("contract", "ceres-council", [], ["occator-refinery", "ceres-council"], "Ceres and USNA renewed the Water Agreement for ten years at 18 scrip/t.")
            else:
                self.water_contract.active = False
                self._emit("contract", "ceres-council", [], ["occator-refinery", "ceres-council"], "The 2151 Water Agreement expired; USNA buyers now face market water prices.")
        elif self.water_contract and self.water_contract.active and self.day % 365 == 0:
            self.water_contract.called_this_year = 0

        for g in self.goods.values():
            g.made_today = 0
            g.used_today = 0
            g.shortage_today = False
        for e in self.employers.values():
            e.revenue_today = 0
            e.payroll_today = 0

        if self.day % 30 == 0:
            self.belt_demand_wave = max(0.76, min(1.24, 1.0 + 0.14 * math.sin(self.day / 180.0) + self.rng.uniform(-0.08, 0.08)))

        # 1. Cargo arrivals (physical GIT -> stock, 70% invoice settlement or partner default!)
        self._settle_arriving_cargo()

        # 2. Daily production & trade (with multilateral partner-to-partner clearing!)
        self._run_production_and_trade()
        self._run_council_and_air()

        # 3. Household & cohort daily life (timed separately)
        tg = time.perf_counter()
        self._run_cohorts_day(dow)
        self.group_cpu_seconds += time.perf_counter() - tg

        ti = time.perf_counter()
        self._run_residents_day(dow)
        self.indiv_cpu_seconds += time.perf_counter() - ti

        # 4. Daily imports (dispatch new Goods-in-Transit orders) & labor/prices
        self._run_imports()
        self._run_labor_market()
        self._update_prices()

        # 5. Monthly settlement, accounting profit, dividends, credit, shares, demographics
        if self.day % 30 == 0:
            self._run_monthly_accounting_and_dividends()
            self._run_monthly_credit_and_banks()
            self._run_monthly_cohort_life()
            self._run_monthly_shares_and_proxies()
            self._run_monthly_drugs_and_health()
            self._run_monthly_demographics()
            self._run_monthly_business_dynamics()
            self._snapshot_month()

        # 6. Yearly aging, share inheritance, drift
        if self.day % 365 == 0:
            self._run_yearly_aging_and_inheritance()
            self._snapshot_year()

        for g in self.goods.values():
            if g.shortage_today:
                g.shortage_days += 1

    # ------------------------------------------------------------------
    # Cargo in Transit, Partner Clearing Triangle & Imports/Exports
    # ------------------------------------------------------------------
    def _dispatch_import(self, partner_id: str, good_id: str, qty: int, buyer_id: str) -> int:
        p = self.partners[partner_id]
        if p.cut_off or qty <= 0:
            return 0
        cap = p.supply_cap_daily.get(good_id, 0) * 14  # fortnightly bulk order cap
        q = min(qty, max(0, cap))
        if q <= 0:
            return 0
        unit_p = p.export_prices.get(good_id, self.goods[good_id].import_price)
        val = q * unit_p
        upfront = (val * 30) // 100
        buyer_cash = self._get_spendable(buyer_id)
        if buyer_cash < upfront:
            q = buyer_cash // max(1, (unit_p * 30) // 100)
            if q <= 0:
                return 0
            val = q * unit_p
            upfront = (val * 30) // 100
        spec = next(row for row in GOOD_SPECS if row[0] == good_id)
        voy = self.rng.randint(spec[6], spec[7])
        maker_sh = (val * DRUG_MAKER_PCT) // 100 if good_id == "drugs" else 0
        shipper_sh = val - maker_sh if good_id == "drugs" else 0
        paid = self._transfer(buyer_id, partner_id, upfront, f"import-{good_id}-deposit")
        cg = CargoInTransit(
            id=self.next_cargo_id, partner=partner_id, direction="import", good=good_id,
            qty=q, unit_price=unit_p, contract_value=val, paid_on_dispatch=paid,
            depart_day=self.day, arrive_day=self.day + voy, firm_id=buyer_id,
            maker_share=maker_sh, shipper_share=shipper_sh,
        )
        self.next_cargo_id += 1
        self.cargo_in_transit.append(cg)
        g = self.goods[good_id]
        g.in_transit_in += q
        g.ordered_import_total += q
        self.employers[buyer_id].payables += (val - paid)
        p.imports_from_partner_total += val
        return q

    def _settle_arriving_cargo(self) -> None:
        if not self.cargo_in_transit:
            return
        remaining: list[CargoInTransit] = []
        for cg in self.cargo_in_transit:
            if cg.arrive_day > self.day:
                remaining.append(cg)
                continue
            p = self.partners[cg.partner]
            if cg.direction == "import":
                g = self.goods[cg.good]
                g.in_transit_in -= cg.qty
                g.stock += cg.qty
                rem_due = max(0, cg.contract_value - cg.paid_on_dispatch)
                emp = self.employers.get(cg.firm_id)
                if emp:
                    emp.payables = max(0, emp.payables - rem_due)
                paid = self._transfer(cg.firm_id, cg.partner, rem_due, f"import-{cg.good}-settle")
                # If firm couldn't pay full invoice, allow bank working-capital overdraft/loan or short
                if paid < rem_due and emp and not emp.is_bank:
                    short = rem_due - paid
                    bank = self.banks[emp.bank_id]
                    if bank.status != "receivership" and self._issue_loan(bank.id, emp.id, short) == short:
                        self._transfer(emp.id, cg.partner, short, f"import-{cg.good}-settle")
                if cg.good == "drugs":
                    p.drug_maker_rev_total += cg.maker_share
                    p.drug_shipper_rev_total += cg.shipper_share
                # Landed cost flows into firm cost accounting
                if emp:
                    emp.cost_month += cg.contract_value
            else:
                # Export arriving at partner (already deducted from Ceres stock on dispatch)
                rem_due = max(0, cg.contract_value - cg.paid_on_dispatch)
                emp = self.employers.get(cg.firm_id)
                if emp:
                    emp.receivables = max(0, emp.receivables - rem_due)
                # Partner credit check: if deeply over credit limit, partner may default on part of invoice!
                if p.clearing_balance < -p.credit_limit and not cg.is_treaty:
                    default_amt = (rem_due * 35) // 100
                    settle_amt = rem_due - default_amt
                    p.defaults_total += 1
                    p.defaulted_scrip_total += default_amt
                    if emp:
                        emp.cost_month += default_amt
                    if settle_amt > 0:
                        self._transfer(cg.partner, cg.firm_id, settle_amt, f"export-{cg.good}-settle")
                else:
                    self._transfer(cg.partner, cg.firm_id, rem_due, f"export-{cg.good}-settle")
        self.cargo_in_transit = remaining

    def _run_imports(self) -> None:
        # Check open inbound quantity per good so we don't over-order while ships are under way
        in_flight: dict[str, int] = {}
        for cg in self.cargo_in_transit:
            if cg.direction == "import":
                in_flight[cg.good] = in_flight.get(cg.good, 0) + cg.qty

        import_targets = (
            ("food",         "mars",  "ceres-vats",           0.90, 0.35),
            ("plastics",     "mars",  "ceres-vats",           0.92, 1.00),
            ("metals",       "belt",  "repair-yard",          0.92, 1.00),
            ("parts",        "belt",  "repair-yard",          0.90, 0.45),
            ("chips_robots", "earth", "repair-yard",          0.92, 1.00),
            ("drugs",        "earth", "clinic-spinning-ward", 0.92, 1.00),
        )
        for gid, pid, buyer_id, trig_frac, imp_share in import_targets:
            g = self.goods[gid]
            p = self.partners[pid]
            if p.cut_off or in_flight.get(gid, 0) > g.used_per_day * 14:
                continue
            target_inv = max(100, int(g.used_per_day * g.target_days * trig_frac))
            if g.stock + in_flight.get(gid, 0) < target_inv:
                want = max(1, int(g.used_per_day * 14 * imp_share))
                if self.employers[buyer_id].status != "failed":
                    self._dispatch_import(pid, gid, want, buyer_id)

    def _dispatch_export(self, partner_id: str, good_id: str, qty: int, price: int, seller_id: str, is_treaty: bool = False) -> int:
        p = self.partners[partner_id]
        if p.cut_off or qty <= 0:
            return 0
        g = self.goods[good_id]
        taken = min(qty, g.stock)
        if taken <= 0:
            return 0
        g.stock -= taken
        g.used_today += taken
        g.shipped_export_total += taken
        val = taken * price
        upfront = (val * 30) // 100
        paid = self._transfer(partner_id, seller_id, upfront, f"export-{good_id}-deposit")
        spec = next(row for row in GOOD_SPECS if row[0] == good_id)
        voy_lo, voy_hi = (spec[6], spec[7]) if spec[6] > 0 else (35, 65)
        if partner_id == "earth":
            voy_lo, voy_hi = 120, 160
        elif partner_id == "mars":
            voy_lo, voy_hi = 75, 105
        else:
            voy_lo, voy_hi = 35, 65
        cg = CargoInTransit(
            id=self.next_cargo_id, partner=partner_id, direction="export", good=good_id,
            qty=taken, unit_price=price, contract_value=val, paid_on_dispatch=paid,
            depart_day=self.day, arrive_day=self.day + self.rng.randint(voy_lo, voy_hi),
            firm_id=seller_id, is_treaty=is_treaty,
        )
        self.next_cargo_id += 1
        self.cargo_in_transit.append(cg)
        emp = self.employers[seller_id]
        emp.receivables += (val - paid)
        emp.revenue_today += val
        emp.revenue_month += val
        p.exports_to_partner_total += val
        if good_id in ("water", "propellant"):
            p.bulk_tonnes_shipped += taken
            self.water_export_margin_month += max(0, taken * (price - g.unit_cost))
        return taken

    def _run_production_and_trade(self) -> None:
        pop_ratio = self.total_population / 1_500_000.0

        # 1. Closed multilateral triangle: Earth buys Belt ore & Mars bulk mfg daily (unless Earth cut off!)
        earth = self.partners["earth"]
        if not earth.cut_off:
            for pid in ("mars", "belt"):
                pt = self.partners[pid]
                if not pt.cut_off and pt.earth_trade_daily > 0:
                    self._transfer("earth", pid, pt.earth_trade_daily, f"tri-{pid}-earth")

        # 2. Power generation (proportional dispatch with slight load noise)
        pw_emp = self.employers["ceres-power"]
        pw_g = self.goods["power"]
        if pw_emp.status != "failed" and pw_emp.staff > 0:
            cap = int(pw_emp.staff * 26)
            if self._is_half_power():
                cap = cap // 2
            load_noise = 0.96 + self.rng.random() * 0.08
            target_stk = max(1, int(pw_g.used_per_day * pw_g.target_days * load_noise))
            want_p = max(0, int(pw_g.used_per_day * load_noise + (target_stk - pw_g.stock) / 2.4))
            made_p = min(cap, want_p)
            self._produce_good("power", made_p)
            pw_emp.cost_month += pw_emp.depreciation_per_day + pw_emp.overhead_per_day
            if made_p > 0:
                pw_g.unit_cost = max(1, (pw_emp.staff * pw_emp.wage + pw_emp.depreciation_per_day + pw_emp.overhead_per_day) // made_p)

        # 3. Water & Propellant at Occator Refinery (uses power!)
        ref = self.employers["occator-refinery"]
        if ref.status != "failed" and ref.staff > 0:
            w_g = self.goods["water"]
            pr_g = self.goods["propellant"]
            w_cap = int(ref.staff * 6.5)
            w_want = max(0, int(w_g.used_per_day + (w_g.used_per_day * w_g.target_days - w_g.stock) / 6.0))
            w_made = min(w_cap, max(0, w_want))
            if w_made > 0:
                pw_need = max(1, w_made // 4)
                pw_got = self._consume_good("power", pw_need)
                w_actual = w_made if pw_got >= pw_need else int(w_made * (pw_got / max(1, pw_need)))
                self._produce_good("water", w_actual)
                w_g.unit_cost = max(1, (ref.staff * ref.wage * 6 // 10 + pw_got * pw_g.price + ref.depreciation_per_day * 6 // 10) // max(1, w_actual))
            # Propellant refined from water + power
            pr_want = max(0, int(pr_g.used_per_day + (pr_g.used_per_day * pr_g.target_days - pr_g.stock) / 6.0))
            pr_cap = int(ref.staff * 2.5)
            pr_target = min(pr_cap, pr_want)
            if pr_target > 0:
                w_in = self._consume_good("water", pr_target)
                pw_in = self._consume_good("power", max(1, pr_target // 2))
                pr_made = min(w_in, pw_in * 2)
                self._produce_good("propellant", pr_made)
                if pr_made > 0:
                    pr_g.unit_cost = max(1, (w_in * w_g.unit_cost + pw_in * pw_g.price + ref.staff * ref.wage * 4 // 10) // pr_made)

        # 4. Food Vats (local ~70% of Ceres food demand; uses water + power + plastics!)
        vats = self.employers["ceres-vats"]
        if vats.status != "failed" and vats.staff > 0:
            fg = self.goods["food"]
            f_cap = int(vats.staff * 14)
            f_want = max(0, int(fg.used_per_day * 0.78 + (fg.used_per_day * fg.target_days - fg.stock) / 8.0))
            f_target = min(f_cap, f_want)
            if f_target > 0:
                pl_need = max(1, f_target // 25)
                pl_got = self._consume_good("plastics", pl_need)
                pw_got = self._consume_good("power", max(1, f_target // 8))
                # If plastics run out (Mars cut off!), vat efficiency drops to 55%!
                eff = 1.0 if pl_got >= pl_need else max(0.55, pl_got / max(1, pl_need))
                f_made = int(f_target * eff)
                self._produce_good("food", f_made)
                if f_made > 0:
                    fg.unit_cost = max(1, (vats.staff * vats.wage + pl_got * self.goods["plastics"].price + pw_got * pw_g.price) // f_made)

        # 5. Repair Yard fabricates parts (from metals + power)
        yard = self.employers["repair-yard"]
        if yard.status != "failed" and yard.staff > 0:
            pt_g = self.goods["parts"]
            m_need = max(1, int(pt_g.used_per_day * 0.6))
            m_got = self._consume_good("metals", m_need)
            pw_got = self._consume_good("power", max(1, m_got // 2))
            p_made = min(int(yard.staff * 0.8), m_got)
            if p_made > 0:
                self._produce_good("parts", p_made)
                pt_g.unit_cost = max(1, (m_got * self.goods["metals"].price + pw_got * pw_g.price + yard.staff * yard.wage // 2) // p_made)

        # 6. Export demand (Water Agreement first call + named partner exports with ceilings & refusals!)
        if not self._is_ice_export_paused() and ref.status != "failed":
            # A. 2151-2181 Water Agreement (Earth/USNA first call @ 18 scrip/t)
            wc = self.water_contract
            if wc and wc.active and not earth.cut_off:
                rem = max(0, wc.yearly_quota - wc.called_this_year)
                daily_call = min(rem, int(wc.yearly_quota // 365))
                if daily_call > 0:
                    sent = self._dispatch_export("earth", "water", daily_call, wc.fixed_price, "occator-refinery", is_treaty=True)
                    wc.called_this_year += sent
                    wc.total_called += sent

            # B. Market exports (spot Earth water, Mars propellant, Belt water)
            for pid, gid in (("earth", "water"), ("mars", "propellant"), ("belt", "water")):
                pt = self.partners[pid]
                if pt.cut_off:
                    continue
                g = self.goods[gid]
                ceil = pt.import_ceilings.get(gid, g.base_price * 2)
                if g.price > ceil:
                    pt.refusals_total += 1
                    continue
                base_q = pt.demand_daily.get(gid, 0)
                want_q = int(base_q * self.belt_demand_wave * pt.credit_tightness())
                if want_q > 0:
                    self._dispatch_export(pid, gid, want_q, g.price, "occator-refinery")

        # 7. Daily firm fixed overhead & depreciation (applies EVEN at staff == 0!)
        for e in self.employers.values():
            if e.status == "failed" or e.is_bank:
                continue
            if e.fixed_capital > 0:
                e.fixed_capital = max(0, e.fixed_capital - e.depreciation_per_day)
            if e.overhead_per_day > 0:
                paid = self._transfer(e.id, "port-office" if e.id != "port-office" else "ceres-council", e.overhead_per_day, "overhead")
                e.cost_month += e.overhead_per_day
                if paid < e.overhead_per_day:
                    e.loss_days += 1

    def _run_council_and_air(self) -> None:
        council = self.employers["ceres-council"]
        air = self.employers["ishaan-air-plant"]
        parts_need = max(1, int(20 * self.scale))
        parts_got = self._consume_good("parts", parts_need) if air.status != "failed" else 0
        pw_got = self._consume_good("power", max(1, int(60 * self.scale))) if air.status != "failed" else 0
        staff_ratio = min(1.0, air.staff / max(1, air.target_staff))
        parts_ratio = min(1.0, parts_got / max(1, parts_need))
        pw_ratio = min(1.0, pw_got / max(1, int(60 * self.scale)))
        service = staff_ratio * 0.45 + parts_ratio * 0.35 + pw_ratio * 0.20
        if service >= 0.85 and air.status != "failed":
            self.air_health = min(100.0, self.air_health + 0.5)
        else:
            self.air_health = max(20.0, self.air_health - (0.9 - service) * 2.5)
        # Council pays air plant operating budget from taxes
        budget = air.staff * air.wage + parts_got * self.goods["parts"].price + pw_got * self.goods["power"].price
        if council.cash >= budget:
            self._transfer("ceres-council", "ishaan-air-plant", budget, "council-air-budget")
        elif budget > 0:
            self._transfer("ceres-council", "ishaan-air-plant", council.cash, "council-air-budget")
        # Emergency Air Right levy if air drops
        if self.air_health < 88.0 and self.emergency_levy == 0:
            self.emergency_levy = 2
            self.tax_rate_income_bps = 1100
            self._emit("air", "ishaan-air-plant", [], ["ceres-council", "ishaan-air-plant"], f"Council enacted a 2% Air Right emergency levy (air {self.air_health:.0f}%).")
        elif self.air_health >= 96.0 and self.emergency_levy > 0:
            self.emergency_levy = 0
            self.tax_rate_income_bps = 900

    # ------------------------------------------------------------------
    # Cohort & Individual Daily Consumption / Wages
    # ------------------------------------------------------------------
    def _run_cohorts_day(self, dow: int) -> None:
        fp = self.goods["food"].price
        pwb = max(1, self.goods["power"].price // 2)
        wtb = max(1, self.goods["water"].price // 4)
        tax_bps = self.tax_rate_income_bps
        work_day = dow < 6  # 6 work shifts/week matching ~26 days/mo

        for c in self.cohorts.values():
            n = c.count
            if n <= 0:
                continue
            eid = TRADE_TO_EMPLOYER.get(c.trade)
            # 1. Wages & income tax
            if work_day and c.employed > 0 and eid and eid in self.employers:
                e = self.employers[eid]
                if e.status != "failed":
                    gross = c.employed * int(e.wage * (0.75 if e.hours_cut else 1.0))
                    paid = self._transfer(e.id, c.account_id, gross, "payroll")
                    e.payroll_today += paid
                    e.cost_month += paid
                    if paid > 0:
                        tax = (paid * tax_bps) // 10000
                        if tax > 0:
                            self._transfer(c.account_id, "ceres-council", tax, "income-tax")

            # 2. Food (2 meals/day, pull from savings if checking low)
            food_need = n * 2
            food_cost = food_need * fp
            if c.money < food_cost and c.deposit > 0:
                pull = min(c.deposit, food_cost - c.money)
                c.deposit -= pull
                c.money += pull
            got_f = self._consume_good("food", min(food_need, c.money // max(1, fp)))
            if got_f > 0:
                rev = self._transfer(c.account_id, "ceres-vats", got_f * fp, "food")
                self.employers["ceres-vats"].revenue_today += rev
                self.employers["ceres-vats"].revenue_month += rev

            # 3. Rent
            ll = "deck-housing" if c.ring == "company-decks" else "ring-housing"
            if self.employers[ll].status != "failed":
                rent = n * c.rent_per_day
                paid_r = self._transfer(c.account_id, ll, rent, "rent")
                self.employers[ll].revenue_today += paid_r
                self.employers[ll].revenue_month += paid_r

            # 4. Utilities (smooth daily 1/3 share to avoid sawtooth aliasing)
            u_n = n // 3
            if u_n > 0:
                pw_got = self._consume_good("power", min(u_n, c.money // pwb))
                if pw_got > 0:
                    pr = self._transfer(c.account_id, "ceres-power", pw_got * pwb, "power-bill")
                    self.employers["ceres-power"].revenue_today += pr
                    self.employers["ceres-power"].revenue_month += pr
                wt_got = self._consume_good("water", min(u_n, c.money // wtb))
                if wt_got > 0:
                    wr = self._transfer(c.account_id, "occator-refinery", wt_got * wtb, "water-buy")
                    self.employers["occator-refinery"].revenue_today += wr
                    self.employers["occator-refinery"].revenue_month += wr

    def _run_residents_day(self, dow: int) -> None:
        fp = self.goods["food"].price
        pwb = max(1, self.goods["power"].price // 2)
        wtb = max(1, self.goods["water"].price // 4)
        tax_bps = self.tax_rate_income_bps
        do_util = (self.day % 3 == 0)
        do_wk = (self.day % 7 == 0)
        owned_open = {e.owner_id for e in self.employers.values() if e.owner_id and e.status != "failed"} if do_wk else set()
        air_pen = (82.0 - self.air_health) * 0.0009 if self.air_health < 82.0 else 0.0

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
                    self._note_choice(p, f"Finished apprenticeship in {self.content.skills[sid].name}.")

            mi = False
            if p.employer and p.doing != "away" and p.sick_days == 0 and p.training_days_left == 0:
                e = self.employers[p.employer]
                if e.status != "failed" and (p.routine.days_mask & (1 << dow)):
                    gross = int(p.wage * (0.75 if e.hours_cut else 1.0))
                    paid = self._transfer(e.id, p.id, gross, "payroll")
                    if paid > 0:
                        e.payroll_today += paid
                        e.cost_month += paid
                        tax = (paid * tax_bps) // 10000
                        if tax > 0:
                            self._transfer(p.id, "ceres-council", tax, "income-tax")
                        mi = e.includes_meal
                    else:
                        e.loss_days += 1

            p.unemployed_days = p.unemployed_days + 1 if (p.employer is None and p.doing != "away") else 0
            if mi and self._consume_good("food", 1) > 0:
                p.fed_today += 1
            for _ in range(1 if mi else 2):
                if p.doing == "away":
                    p.fed_today += 1
                    continue
                if p.money < fp and p.deposit > 0:
                    pull = min(p.deposit, fp - p.money)
                    p.deposit -= pull
                    p.money += pull
                if p.money >= fp and self._consume_good("food", 1) > 0:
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
                    if p.money >= pwb and self._consume_good("power", 1) > 0:
                        self._transfer(p.id, "ceres-power", pwb, "power-bill")
                    if p.money >= wtb and self._consume_good("water", 1) > 0:
                        self._transfer(p.id, "occator-refinery", wtb, "water-buy")

            if do_wk and p.doing != "away":
                self._pursue_ambition(p, owned_open)
                # Sweep excess checking into savings deposit (same bank, zero external leak!)
                cushion = 800 if p.home != "outer-rings-terrace" else 2200
                if p.money > cushion + 250:
                    mv = (p.money - cushion) // 3
                    p.money -= mv
                    p.deposit += mv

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

    # ------------------------------------------------------------------
    # Monthly Accounting, Dividends, Water Royalties & CapEx
    # ------------------------------------------------------------------
    def _run_monthly_accounting_and_dividends(self) -> None:
        fam_cohorts = [c for c in self.cohorts.values() if c.shareholder and c.shares > 0]
        tot_sh = sum(c.shares for c in fam_cohorts)
        ref = self.employers["occator-refinery"]

        # 1. Water royalty (bounded to 15% of net water export margin!)
        roy_pool = min(max(0, ref.cash // 4), (max(0, self.water_export_margin_month) * 15) // 100)
        per_share = roy_pool // TOTAL_SHARES if roy_pool > 0 else 0
        self.last_water_royalty_per_share = per_share
        self.water_export_margin_month = 0
        if per_share > 0:
            for r in self.shares.ranges:
                amt = r.count * per_share
                payee = r.proxy if (r.proxy and r.proxy in self.employers and not self.employers[r.proxy].is_bank) else r.holder
                self._transfer(ref.id, payee, amt, "water-royalty-proxy" if r.proxy else "water-royalty")

        # 2. Corporate accounting profit, taxes, retention/CapEx, and dividend payout (NO raw-cash dump!)
        for e in self.employers.values():
            if e.status == "failed" or e.is_bank:
                continue
            net = e.revenue_month - e.cost_month
            e.profit_month = net
            e.revenue_month = 0
            e.cost_month = 0
            if net <= 0:
                continue
            # Corporate profit tax
            if e.kind not in ("council", "registry", "air"):
                tax = (net * self.tax_rate_profit_bps) // 10000
                if tax > 0:
                    self._transfer(e.id, "ceres-council", tax, "corp-tax")
                    net -= tax
            # Retain 45% for working capital & CapEx; distribute 55% of NET PROFIT (capped at spendable surplus)
            div_pool = min((net * 55) // 100, max(0, e.cash - e.staff * e.wage * 20))
            if div_pool <= 0:
                continue
            owners = self.owners.get(e.id, {})
            for ok, pct in owners.items():
                amt = (div_pool * pct) // 100
                if amt <= 0:
                    continue
                if ok == "earth":
                    if not self.partners["earth"].cut_off:
                        self._transfer(e.id, "earth", amt, "earth-dividend")
                elif ok == "families" and tot_sh > 0:
                    for c in fam_cohorts:
                        part = (amt * c.shares) // tot_sh
                        if part > 0:
                            self._transfer(e.id, c.account_id, part, "family-dividend")
                elif ok.startswith("person:") and ok[7:] in self.people:
                    paid = self._transfer(e.id, ok[7:], min(amt, 2500), "owner-draw")
                    if paid > 0:
                        self._note_choice(self.people[ok[7:]], f"Drew {paid} scrip profit from {e.name}.", tag="owner-draw")
                elif ok in self.employers and ok != e.id:
                    self._transfer(e.id, ok, amt, "council-dividend")
            # Reinvest part of retained profit into equipment replacement (Earth chips_robots already imported separately)
            reinv = (net * 20) // 100
            if reinv > 0 and e.cash > e.staff * e.wage * 30:
                spent = self._transfer(e.id, "repair-yard", min(reinv, e.cash // 6), "capex-local")
                if spent > 0:
                    e.fixed_capital += spent
                    e.equipment_health = min(100, e.equipment_health + 4)

    # ------------------------------------------------------------------
    # Monthly Endogenous Banking, Credit, Defaults, Council & Vital Restructuring
    # ------------------------------------------------------------------
    def _run_monthly_credit_and_banks(self) -> None:
        # 1. Interest on loans & deposits + banking clearing fee
        for bid, bank in self.banks.items():
            # Monthly rates from APR bps
            m_loan_rate = bank.apr_loan_bps / 120000.0
            m_dep_rate = bank.apr_deposit_bps / 120000.0

            # Deposit interest (paid out of bank equity to depositors)
            if bank.status != "receivership" and bank.equity > bank.deposits // 100:
                for c in self.cohorts.values():
                    if c.bank_id == bid and c.deposit > 0:
                        intr = int(c.deposit * m_dep_rate)
                        if intr > 0 and bank.equity > intr:
                            self._transfer(bid, c.account_id, intr, "deposit-interest")
                            bank.interest_paid_total += intr
                for p in self.people.values():
                    if p.bank_id == bid and p.deposit > 0:
                        intr = int(p.deposit * m_dep_rate)
                        if intr > 0 and bank.equity > intr:
                            self._transfer(bid, p.id, intr, "deposit-interest")
                            bank.interest_paid_total += intr

            # Bank staff payroll
            bemp = self.employers[bid]
            pay = bemp.staff * bemp.wage * 26
            if bank.equity > pay * 2:
                bank.equity -= 0  # transfer handles exact debit
                # Pay bank staff pool to a representative cohort in same bank
                dst = next((c for c in self.cohorts.values() if c.bank_id == bid and c.count > 0), None)
                if dst:
                    self._transfer(bid, dst.account_id, pay, "bank-payroll")

        # 2. Loan interest & principal service — COHORTS (with real DSTI underwriting & defaults!)
        for c in self.cohorts.values():
            if c.debt <= 0 or c.count <= 0:
                continue
            bank = self.banks[c.bank_id]
            intr = max(1, int(c.debt * (bank.apr_loan_bps / 120000.0)))
            paid_i = self._transfer(c.account_id, bank.id, intr, "loan-interest")
            bank.interest_income_total += paid_i
            prin_due = max(1, c.debt // 24)
            paid_p = self._repay_loan_principal(c.account_id, bank.id, prin_due, allow_savings=True)
            if paid_i < intr or paid_p < prin_due // 2:
                c.missed_debt_months += 1
                c.credit_score = max(15, c.credit_score - 8)
                if c.missed_debt_months >= 3:
                    # Realistic partial write-off (12% of distressed cohort debt) -> hits bank EQUITY!
                    wo = max(1, int(c.debt * 0.12))
                    self._write_off_loan(c.account_id, bank.id, wo)
                    c.missed_debt_months = 0
                    c.default_cooldown_months = 6
            else:
                c.missed_debt_months = max(0, c.missed_debt_months - 1)
                c.credit_score = min(98, c.credit_score + 1)
            if c.default_cooldown_months > 0:
                c.default_cooldown_months -= 1

        # 3. Loan interest & principal service — FIRMS & COUNCIL (Council can default!)
        for e in self.employers.values():
            if e.is_bank or e.debt <= 0:
                continue
            bank = self.banks[e.bank_id]
            intr = max(1, int(e.debt * (bank.apr_loan_bps / 120000.0)))
            paid_i = self._transfer(e.id, bank.id, intr, "loan-interest")
            bank.interest_income_total += paid_i
            prin_due = max(1, e.debt // 36)
            paid_p = self._repay_loan_principal(e.id, bank.id, prin_due)
            if paid_i < intr:
                if e.id == "ceres-council":
                    self.council_defaults_total += 1
                    self._write_off_loan(e.id, bank.id, max(1, e.debt // 20))
                    self.tax_rate_income_bps = min(1600, self.tax_rate_income_bps + 100)
                    self._emit("failure", e.place, [], [e.id, bank.id], f"Ceres Council defaulted on debt service to {bank.name}; taxes raised.")
                else:
                    e.debt_defaults += 1
                    if e.debt_defaults >= 3:
                        self._write_off_loan(e.id, bank.id, max(1, e.debt // 10))
                        e.debt_defaults = 0
            else:
                e.debt_defaults = max(0, e.debt_defaults - 1)

        # 4. Individual loan service
        for p in self.people.values():
            if p.debt <= 0:
                continue
            bank = self.banks[p.bank_id]
            intr = max(1, int(p.debt * (bank.apr_loan_bps / 120000.0)))
            paid_i = self._transfer(p.id, bank.id, intr, "loan-interest")
            bank.interest_income_total += paid_i
            paid_p = self._repay_loan_principal(p.id, bank.id, max(1, p.debt // 18), allow_savings=True)
            if paid_i < intr:
                p.credit_score = max(15, p.credit_score - 6)
            else:
                p.credit_score = min(100, p.credit_score + 1)

        # 5. Update bank CAR, APR spreads, receivership & recapitalization!
        fam_cohorts = [c for c in self.cohorts.values() if c.shareholder and c.shares > 0]
        tot_sh = sum(c.shares for c in fam_cohorts)
        for bid, bank in self.banks.items():
            ann_def = (bank.writeoffs_year * 12) / max(1, bank.loans + bank.writeoffs_year)
            entered = bank.update_rates_and_status(ann_def)
            if entered:
                self._emit("failure", self.employers[bid].place, [], [bid], f"{bank.name} fell below 2% CAR and entered receivership.")
            if bank.status == "receivership":
                # Recapitalization: Earth/USNA injects equity if open (diluting local bank ownership!), else Council
                need = max(1_000_000, int(bank.loans * 0.08) - bank.equity)
                if not self.partners["earth"].cut_off and bid == "usna-finance":
                    self._transfer("earth", bid, need, "bank-recap", allow_overdraft=True)
                    bank.recaps_total += 1
                    bank.status = "stressed"
                elif self.employers["ceres-council"].cash >= need:
                    self._transfer("ceres-council", bid, need, "bank-recap")
                    bank.owners = {"ceres-council": 50, "families": 50}
                    bank.recaps_total += 1
                    bank.status = "stressed"
                elif not self.partners["earth"].cut_off:
                    # USNA rescues local Credit Union and gains stake (organic geopolitical shift!)
                    self._transfer("earth", bid, need, "bank-recap", allow_overdraft=True)
                    bank.owners = {"earth": 40, "families": 60}
                    bank.recaps_total += 1
                    bank.status = "stressed"
                    self._emit("business", self.employers[bid].place, [], [bid], f"USNA recapitalized {bank.name} with {need:,} scrip for a 40% stake.")
            elif bank.car() > 0.14 and self.day % 90 == 0:
                # Bank dividends (50% of excess equity above 12.5% CAR)
                excess = bank.equity - int(bank.loans * 0.125)
                div = max(0, excess // 4)
                if div > 0:
                    for ok, pct in bank.owners.items():
                        part = (div * pct) // 100
                        if part <= 0:
                            continue
                        if ok == "earth" and not self.partners["earth"].cut_off:
                            self._transfer(bid, "earth", part, "bank-dividend")
                        elif ok == "families" and tot_sh > 0:
                            for c in fam_cohorts:
                                sh_p = (part * c.shares) // tot_sh
                                if sh_p > 0:
                                    self._transfer(bid, c.account_id, sh_p, "bank-dividend")
                        elif ok in self.employers and not self.employers[ok].is_bank:
                            self._transfer(bid, ok, part, "bank-dividend")

            # Sync employer view mirror
            self.employers[bid].status = "open" if bank.status == "open" else ("strained" if bank.status == "stressed" else "failed")
            self.employers[bid].cash = max(0, bank.equity)
            if self.day % 360 == 0:
                bank.writeoffs_year = 0

        # 6. Endogenous new lending (DEMAND-DRIVEN, CAR-throttled — never pushes loans blindly!)
        for c in self.cohorts.values():
            if c.count <= 0 or c.default_cooldown_months > 0 or c.credit_score < 55:
                continue
            bank = self.banks[c.bank_id]
            mult = bank.credit_multiplier()
            if mult <= 0.0:
                continue
            # Household borrows ONLY if checking is tight & DSTI passes underwriting (<= 28% of wage!)
            if c.money < c.count * 240 and c.employed > 0:
                eid = TRADE_TO_EMPLOYER.get(c.trade)
                mo_inc = c.employed * (self.employers[eid].wage if eid else 40) * 26
                cur_svc = int(c.debt * (bank.apr_loan_bps / 120000.0)) + c.debt // 24
                if mo_inc > 0 and cur_svc < int(mo_inc * 0.28):
                    want = min(int(c.count * 320 * mult), max(0, int((mo_inc * 0.28 - cur_svc) * 8)))
                    if want > c.count * 10:
                        self._issue_loan(bank.id, c.account_id, want)
                        self.loans_issued_total += max(1, want // 1000)
                        self.loans_month += max(1, want // 1000)

        for e in self.employers.values():
            if e.is_bank or e.status == "failed" or e.staff <= 0:
                continue
            bank = self.banks[e.bank_id]
            mult = bank.credit_multiplier()
            if mult <= 0.0:
                continue
            payroll_mo = e.staff * e.wage * 26
            if e.cash < payroll_mo // 2 and e.debt < e.fixed_capital:
                need = int(min(payroll_mo // 2, (e.fixed_capital - e.debt) // 4) * mult)
                if need > 1000:
                    self._issue_loan(bank.id, e.id, need)
                    self.loans_issued_total += 1
                    self.loans_month += 1

    # ------------------------------------------------------------------
    # Inelastic Long-Life Drugs & Health/Mortality Harm
    # ------------------------------------------------------------------
    def _run_monthly_drugs_and_health(self) -> None:
        dg = self.goods["drugs"]
        price = dg.price
        # Inelastic demand: elasticity -0.22 (patients drain savings before skipping doses!)
        price_ratio = max(0.5, price / max(1, dg.base_price))
        demand_mult = min(1.05, max(0.55, price_ratio ** -0.22))
        short_any = False

        for c in self.cohorts.values():
            if not c.on_drugs or c.count <= 0:
                continue
            # ~1.2 doses/patient/month
            want = max(1, int(c.count * 1.2 * demand_mult))
            cost_one = price
            # Drain savings to buy essential doses before cutting back
            need_cash = want * cost_one
            if c.money < need_cash and c.deposit > 0:
                pull = min(c.deposit, need_cash - c.money)
                c.deposit -= pull
                c.money += pull
            afford = c.money // max(1, cost_one)
            got = self._consume_good("drugs", min(want, afford))
            if got > 0:
                self._transfer(c.account_id, "clinic-spinning-ward", got * cost_one, "long-life-drugs")
                self.employers["clinic-spinning-ward"].revenue_month += got * cost_one
            cov_now = got / max(1, want)
            if cov_now < 0.8:
                short_any = True
            c.drug_coverage = max(0.0, min(1.0, c.drug_coverage * 0.72 + cov_now * 0.28))

            # Missed doses harm life expectancy over months (especially old/mid patients!)
            if c.drug_coverage < 0.75:
                gap = 0.75 - c.drug_coverage
                rate = gap * (0.012 if c.age_band == "old" else 0.004)
                extra_deaths = int(c.count * rate)
                if extra_deaths > 0 and extra_deaths < c.count:
                    self._apply_cohort_deaths(c, extra_deaths, from_drugs=True)

        for p in self.people.values():
            if not p.on_drugs or p.doing == "away":
                continue
            cost = price
            if p.money < cost and p.deposit > 0:
                pull = min(p.deposit, cost - p.money)
                p.deposit -= pull
                p.money += pull
            if p.money >= cost and self._consume_good("drugs", 1) > 0:
                self._transfer(p.id, "clinic-spinning-ward", cost, "long-life-drugs")
                p.drug_coverage = min(1.0, p.drug_coverage + 0.18)
            else:
                p.drug_coverage = max(0.0, p.drug_coverage - 0.12)
                if p.drug_coverage < 0.6:
                    p.health = max(15, p.health - 4)

        if short_any:
            self.drug_shortage_months += 1

    def _apply_cohort_deaths(self, c: Cohort, deaths: int, from_drugs: bool = False) -> None:
        take = min(deaths, c.count - 1)
        if take <= 0:
            return
        # Estate stays on Ceres inside surviving heirs in same cohort (or shareholder transfer)
        c.count -= take
        if c.employed > c.count:
            c.employed = c.count
        self.deaths_total += take
        self.expected_population -= take
        if from_drugs:
            self.drug_deaths_total += take

    # ------------------------------------------------------------------
    # Cohort Labor, Vacancy-Driven Wages & Housing Mobility
    # ------------------------------------------------------------------
    def _run_monthly_cohort_life(self) -> None:
        # 1. Wage setting — STRICTLY from unfilled vacancies + profit margin + CPI (fixes 1,521/day bug!)
        for e in self.employers.values():
            if e.status == "failed" or e.is_bank:
                continue
            openings = max(0, e.target_staff - e.staff)
            payroll_mo = max(1, e.staff * e.wage * 26)
            runway_days = e.cash / max(1, e.staff * e.wage) if e.staff > 0 else 999.0
            # Expand target_staff slightly only if very profitable AND fully staffed
            if openings == 0 and e.profit_month > payroll_mo // 3 and e.kind in ("refinery", "vats", "yard", "port", "hiring", "clinic", "housing"):
                e.target_staff = int(e.target_staff * 1.006) + (1 if e.target_staff < 200 else 0)
            # Raise wages ONLY when actually short-staffed AND profitable (NEVER because rent cash piled up!)
            if openings > max(0, e.target_staff // 25) and e.profit_month >= 0 and runway_days >= 18:
                bump = max(1, int(e.wage * 0.02))
                e.wage += bump
                if bump >= 2 and self.rng.random() < 0.35:
                    self._emit("wage", e.place, [], [e.id], f"{e.name} raised pay to {e.wage} scrip/day to fill {openings:,} openings.")
            elif (runway_days < 12 or e.profit_month < 0) and e.kind != "council":
                if e.target_staff > e.min_staff:
                    e.target_staff = max(e.min_staff, int(e.target_staff * 0.98))
                if e.wage > max(26, int(e.base_wage * 0.72)):
                    e.wage = max(26, e.wage - max(1, e.wage // 40))

        # 2. Cohort hiring & layoffs
        unemp = [c for c in self.cohorts.values() if c.trade == "unemployed" and c.count > 0]
        hiring_trades = []
        for trade, eid in TRADE_TO_EMPLOYER.items():
            if eid and eid in self.employers:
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
                    dst = self._ensure_cohort(uc.ring, trade, uc.age_band, uc.means_band, uc.shareholder, serious=uc.serious, bank_id=uc.bank_id)
                    moved = self._move_cohort_people(uc, dst, take, transfer_shares=uc.shareholder)
                    e.staff += moved
                    openings -= moved
                    self.hires_month += moved

        for trade, eid in TRADE_TO_EMPLOYER.items():
            if not eid or eid not in self.employers:
                continue
            e = self.employers[eid]
            if e.status != "failed" and e.staff > e.target_staff and (e.cash < e.staff * e.wage * 12 or e.profit_month < 0):
                excess = min(e.staff - e.target_staff, max(50, int(e.staff * 0.04)))
                for c in list(self.cohorts.values()):
                    if excess <= 0:
                        break
                    if c.trade == trade and c.employed > 0:
                        lay = min(excess, c.employed, c.count)
                        if lay > 0:
                            dst = self._ensure_cohort(c.ring, "unemployed", c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                            moved = self._move_cohort_people(c, dst, lay, transfer_shares=c.shareholder)
                            e.staff = max(0, e.staff - moved)
                            excess -= moved
                            self.layoffs_month += moved
                            self.layoffs_total += moved

        # 3. Trade switching toward meaningfully higher wages
        if len(hiring_trades) >= 2:
            best_w, best_tr, best_e = hiring_trades[0]
            if best_e.staff < best_e.target_staff:
                for c in list(self.cohorts.values()):
                    if c.trade in ("unemployed", best_tr) or c.count < 500 or best_e.staff >= best_e.target_staff:
                        continue
                    cur_eid = TRADE_TO_EMPLOYER.get(c.trade)
                    if cur_eid and cur_eid in self.employers and best_w >= int(self.employers[cur_eid].wage * 1.12):
                        sw = min(best_e.target_staff - best_e.staff, int(c.count * 0.03))
                        if sw > 0:
                            dst = self._ensure_cohort(c.ring, best_tr, c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                            moved = self._move_cohort_people(c, dst, sw, transfer_shares=c.shareholder)
                            self.employers[cur_eid].staff = max(0, self.employers[cur_eid].staff - moved)
                            best_e.staff += moved
                            self.job_switches_month += moved

        # 4. Housing mobility
        for c in list(self.cohorts.values()):
            if c.count < 200:
                continue
            pc = (c.money + c.deposit) // c.count
            r_idx = RING_LADDER.index(c.ring)
            if pc > 3500 and r_idx < 3:
                mv = max(1, int(c.count * 0.03))
                dst = self._ensure_cohort(RING_LADDER[r_idx + 1], c.trade, c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                self._move_cohort_people(c, dst, mv, transfer_shares=c.shareholder)
            elif pc < 90 and r_idx > 0:
                mv = max(1, int(c.count * 0.05))
                dst = self._ensure_cohort(RING_LADDER[r_idx - 1], c.trade, c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                self._move_cohort_people(c, dst, mv, transfer_shares=c.shareholder)

        # 5. Surplus wealth spending on local services (keeps money circulating without caps!)
        for c in self.cohorts.values():
            if c.count <= 0:
                continue
            pc = (c.money + c.deposit) // c.count
            if pc > 4500 and c.money > c.count * 1200:
                spend = (c.money - c.count * 1000) // 12
                self._transfer(c.account_id, "wanjiru-counter", (spend * 18) // 100, "luxury-local")
                self._transfer(c.account_id, "emeka-bots", (spend * 20) // 100, "bot-purchase")
                self._transfer(c.account_id, "clinic-spinning-ward", (spend * 24) // 100, "private-clinic")
                self._transfer(c.account_id, "ring-housing", (spend * 18) // 100, "housing-upgrade")
                if not self.partners["earth"].cut_off:
                    self._transfer(c.account_id, "earth", (spend * 20) // 100, "earth-clinic-visit")

        self._recount_staff()

    def _recount_staff(self) -> None:
        for e in self.employers.values():
            e.staff = 0
        for p in self.people.values():
            if p.employer and p.employer in self.employers:
                self.employers[p.employer].staff += 1
        for c in self.cohorts.values():
            if c.employed > 0:
                eid = TRADE_TO_EMPLOYER.get(c.trade)
                if eid and eid in self.employers:
                    self.employers[eid].staff += c.employed

    # ------------------------------------------------------------------
    # Shares, Proxies, Duty Shifts & Rare Sale from Ruin
    # ------------------------------------------------------------------
    def _run_monthly_shares_and_proxies(self) -> None:
        self.shares.expire_proxies(self.day)
        ref = self.employers["occator-refinery"]
        per_share = self.last_water_royalty_per_share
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

        # Proxies driven by debt, distance, and boredom
        adv_per_share = max(60, per_share * 10)
        boredom = 0.025 if (self.air_health >= 95.0 and not self.emergency_levy) else 0.005
        debt_pressure = 0.03 if self.banks["ceres-credit"].ldr() > 0.85 else 0.01
        prev_prox = self.shares.vote_tally()["proxied_total"]
        for c in self.cohorts.values():
            if not c.shareholder or c.shares <= 0 or c.serious or c.count <= 0:
                continue
            pc = (c.money + c.deposit) // c.count
            rate = (0.14 if pc < 450 else 0.05 if pc < 1500 else 0.015) + boredom + debt_pressure
            want = int(c.shares * rate)
            if want <= 0:
                continue
            backer = "earth" if (not self.partners["earth"].cut_off and self.rng.random() < 0.60) else ref.id
            if backer == ref.id and ref.cash < want * adv_per_share:
                continue
            signed = self.shares.grant_proxy(c.account_id, want, "usna-finance" if backer == "earth" else ref.id, self.day + 365)
            if signed > 0:
                self._transfer(backer, c.account_id, signed * adv_per_share, "proxy-advance")

        # Rare sale from ruin (reachable when shareholder cohort is deeply broke & indebted!)
        sale_p = max(500, adv_per_share * 3)
        for c in self.cohorts.values():
            if c.shareholder and c.shares > 0 and c.count > 0:
                net_pc = (c.money + c.deposit - c.debt) // c.count
                if net_pc < -150 and (c.money + c.deposit) // c.count < 250:
                    qty = min(c.shares, self.rng.randint(1, 3))
                    buyer = "earth" if not self.partners["earth"].cut_off else ref.id
                    if buyer == ref.id and ref.cash < qty * sale_p:
                        continue
                    moved = self.shares.transfer_some(c.account_id, "usna-finance" if buyer == "earth" else ref.id, qty, clear_proxy=True, new_serious=False)
                    if moved > 0:
                        c.shares -= moved
                        self._transfer(buyer, c.account_id, moved * sale_p, "share-sale")
                        self.shares.sales_from_ruin += moved
                        self._emit("share", "claims-exchange", [], ["usna-finance" if buyer == "earth" else ref.id],
                                   f"Ruined shareholders sold {moved} founding certificate(s) for {moved * sale_p:,} scrip.")

        vt = self.shares.vote_tally()
        if abs(vt["proxied_total"] - prev_prox) >= 400:
            self._emit("votes", "civic-registry", [], ["usna-finance", "occator-refinery"],
                       f"Proxied founding votes shifted from {prev_prox:,} to {vt['proxied_total']:,} ({vt['serious_direct']:,} serious held direct).")
        self.shares.history.append({"day": self.day, **vt})

    # ------------------------------------------------------------------
    # Demographics, Aging & Generational Share Drift
    # ------------------------------------------------------------------
    def _run_monthly_demographics(self) -> None:
        tot_pop = sum(c.count for c in self.cohorts.values()) + len(self.people)
        unemp_pop = sum(c.count for c in self.cohorts.values() if c.trade == "unemployed")
        unemp_rate = unemp_pop / max(1, tot_pop)
        # Births & ordinary deaths
        young = [c for c in self.cohorts.values() if c.age_band == "young" and c.count > 100]
        old = [c for c in self.cohorts.values() if c.age_band == "old" and c.count > 100]
        if young:
            b = max(1, int(tot_pop * 0.00105))
            per_b = b // len(young)
            for yc in young:
                yc.count += per_b
                if yc.trade != "unemployed":
                    yc.employed += per_b
                self.births_total += per_b
                self.expected_population += per_b
        if old:
            d = max(1, int(tot_pop * 0.00085))
            per_d = d // len(old)
            for oc in old:
                if oc.count > per_d + 50:
                    self._apply_cohort_deaths(oc, per_d, from_drugs=False)

        # Migration: people leave when jobs/food/air are bad, arrive when Ceres pays
        if unemp_rate < 0.14 and self.air_health > 85.0:
            arr = max(1, int(tot_pop * (0.0032 if self.employers["occator-refinery"].wage >= 55 else 0.0015)))
            dst = self._ensure_cohort("company-decks", "unemployed", "young", "poor", False, bank_id="ceres-credit")
            dst.count += arr
            self.arrivals_total += arr
            self.expected_population += arr
            if self.day % 180 == 0:
                self._emit("migration", "port-office", [], ["port-office"], f"{arr:,} new workers arrived at Ceres looking for berths.")
        if unemp_rate > 0.12 or self.air_health < 80.0:
            dep = max(1, int(tot_pop * 0.0022))
            src = next((c for c in self.cohorts.values() if c.trade == "unemployed" and not c.shareholder and c.count > dep + 50), None)
            if src:
                src.count -= dep
                self.departures_total += dep
                self.expected_population -= dep

    def _run_yearly_aging_and_inheritance(self) -> None:
        for p in self.people.values():
            p.age += 1
        # Cohort aging + generational seriousness drift on inherited founding shares
        for c in list(self.cohorts.values()):
            if c.age_band == "old" and c.shares > 0 and c.count > 10:
                inh = max(1, c.shares // 35)
                self.shares.inheritances += inh
                # 65% of serious heirs drift out; 15% of checked-out step up
                if c.serious:
                    drift = (inh * 65) // 100
                    if drift > 0:
                        self.shares.flip_seriousness(c.account_id, drift, to_serious=False)
                else:
                    step = (inh * 15) // 100
                    if step > 0:
                        self.shares.flip_seriousness(c.account_id, step, to_serious=True)
        # Age one older non-written resident rarely
        older = [p for p in self.people.values() if not p.written and p.age >= 72]
        if older and self.rng.random() < 0.25:
            dead = older[0]
            dead.age = 22
            dead.health = 92
            self._note_choice(dead, "Estate settled and passed whole to a young heir.")
            self._emit("death", dead.home, [dead.id], [], f"{dead.name}'s household passed the lease to a young heir.")

    # ------------------------------------------------------------------
    # Labor Market, Dual Insolvency & Vital Monopoly Restructuring
    # ------------------------------------------------------------------
    def _run_labor_market(self) -> None:
        for e in self.employers.values():
            if e.status == "failed" or e.is_bank:
                continue
            payroll_day = e.staff * e.wage
            # Dual insolvency check (Poledna 2023):
            #   (a) Illiquid + cannot meet overhead/payroll for 12+ days
            #   (b) Zero-staff zombie firm failing to cover overhead for 45+ days
            if e.cash < payroll_day + e.overhead_per_day:
                e.loss_days += 1
                e.hours_cut, e.status = True, "strained"
                if e.staff > e.min_staff and e.loss_days >= 3:
                    self._lay_off_one(e)
                elif e.loss_days >= 12 and e.kind != "council":
                    if e.vital:
                        self._restructure_vital_firm(e)
                    else:
                        self._fail_employer(e)
                    continue
            elif e.staff == 0 and e.loss_days >= 45 and e.kind != "council":
                self._fail_employer(e)
                continue
            else:
                e.loss_days = max(0, e.loss_days - 1)
                e.hours_cut = (payroll_day > 0 and e.cash < payroll_day * 8)
                e.status = "strained" if e.hours_cut else "open"

        open_emps = [
            e for e in self.employers.values()
            if e.status == "open" and not e.is_bank and not e.hours_cut and e.staff < e.target_staff
            and e.cash > max(e.wage * 14, e.staff * e.wage * 10) and (self.day - e.last_layoff_day) >= 14
        ]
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

    def _restructure_vital_firm(self, e: Employer) -> None:
        """Restructure a vital monopoly instead of deleting it: dilute ownership, write off debt."""
        e.restructures += 1
        self.restructures_total += 1
        if e.debt > 0:
            self._write_off_loan(e.id, e.bank_id, max(1, e.debt // 3))
        # Ownership shifts to Earth/USNA (if open) or Council
        if not self.partners["earth"].cut_off and e.id != "ishaan-air-plant":
            self.owners[e.id] = {"earth": 55, "families": 30, "ceres-council": 15}
            self._transfer("earth", e.id, max(500_000, e.min_staff * e.wage * 20), "restructure-recap")
        else:
            self.owners[e.id] = {"ceres-council": 65, "families": 35}
            if self.employers["ceres-council"].cash > e.min_staff * e.wage * 10:
                self._transfer("ceres-council", e.id, e.min_staff * e.wage * 10, "restructure-recap")
        e.loss_days = 0
        e.status = "strained"
        e.hours_cut = True
        self._emit("failure", e.place, [], [e.id], f"{e.name} was restructured after insolvency; ownership diluted.")

    def _fail_employer(self, e: Employer) -> None:
        if e.debt > 0:
            self._write_off_loan(e.id, e.bank_id, e.debt)
        e.status = "failed"
        for p in self.people.values():
            if p.employer == e.id:
                p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = None, 0, None, True, None
        for c in list(self.cohorts.values()):
            if TRADE_TO_EMPLOYER.get(c.trade) == e.id and c.count > 0:
                dst = self._ensure_cohort(c.ring, "unemployed", c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                self._move_cohort_people(c, dst, c.count, transfer_shares=c.shareholder)
        e.staff = 0
        self.failures_month += 1
        self.failures_total += 1
        self._emit("failure", e.place, [], [e.id], f"{e.name} closed after insolvency.")

    def _run_monthly_business_dynamics(self) -> None:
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
            if p.money < cap and p.deposit > 0:
                pull = min(p.deposit, cap - p.money)
                p.deposit -= pull
                p.money += pull
            if p.money < cap:
                continue
            vid = f"venture-{self.next_venture_id}"
            self.next_venture_id += 1
            vname = f"{p.name.split()[-1]} {suffix}"
            if p.employer:
                self.employers[p.employer].staff = max(0, self.employers[p.employer].staff - 1)
            self.employers[vid] = Employer(
                vid, vname, place, kind, best_sid, p.id, 0, wage, wage, 12, 1, 1, "open",
                includes_meal=meal, equipment_health=95, founded_day=self.day,
                bank_id=p.bank_id, overhead_per_day=35, fixed_capital=30_000,
            )
            self.owners[vid] = {f"person:{p.id}": 100}
            self._transfer(p.id, vid, cap, "business-investment")
            p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = vid, wage, f"Owner, {vname}", False, place
            self.ventures_founded_total += 1
            self._note_choice(p, f"Invested {cap:,} scrip to launch {vname}.")
            self._emit("business", place, [p.id], [vid], f"{p.name} opened {vname} with {cap:,} scrip in startup capital.")
            break

    # ------------------------------------------------------------------
    # Adaptive Cost-Plus Markup Pricing (NO 65% Markup Cap!)
    # ------------------------------------------------------------------
    def _update_prices(self) -> None:
        do_review = (self.day % 7 == 0)
        for gid, g in self.goods.items():
            g.made_per_day = (g.made_per_day * 6 + g.made_today) // 7
            g.used_per_day = (g.used_per_day * 6 + g.used_today) // 7
            if not do_review:
                continue
            inv_days = g.stock / max(1, g.used_per_day)
            ratio = inv_days / max(1, g.target_days)
            # Adaptive markup — NO artificial upper cap at 65% (6500 bps)!
            if ratio < 0.85:
                step = 180 if ratio < 0.50 else 80
                g.markup_bps += step
            elif ratio > 1.25:
                step = 120 if ratio > 1.60 else 60
                g.markup_bps = max(300, g.markup_bps - step)
            if g.markup_bps > g.peak_markup_bps:
                g.peak_markup_bps = g.markup_bps
            # Cost-plus target price from unit cost (or import price for imported goods)
            base_cost = g.unit_cost if g.unit_cost > 0 else g.import_price
            spec = next(row for row in GOOD_SPECS if row[0] == gid)
            if spec[5] is not None and gid in ("plastics", "metals", "chips_robots", "drugs"):
                base_cost = max(base_cost, self.partners[spec[5]].export_prices.get(gid, g.import_price))
            target_p = max(1, int(round(base_cost * (1.0 + g.markup_bps / 10000.0))))
            old_p = g.price
            if target_p != old_p:
                move = max(1, abs(target_p - old_p) // 5)
                g.price = old_p + move if target_p > old_p else max(1, old_p - move)
                if abs(g.price - old_p) >= max(2, g.base_price // 4):
                    self._emit("price", "docks-concourse", [], [], f"{g.name} moved to {g.price} scrip/{g.unit} (markup {g.markup_bps / 100:.0f}%, stock {g.stock:,}).")

    # ------------------------------------------------------------------
    # Reporting & Snapshots (Exact api.py Schema v1!)
    # ------------------------------------------------------------------
    def _compute_totals(self) -> dict[str, Any]:
        buckets: list[tuple[int, int]] = []
        employed = 0
        seeking = 0
        for p in self.people.values():
            buckets.append((p.money + p.deposit, 1))
            if p.employer:
                employed += 1
            elif p.seeking:
                seeking += 1
        for c in self.cohorts.values():
            if c.count <= 0:
                continue
            buckets.append(((c.money + c.deposit) // c.count, c.count))
            employed += c.employed
            if c.trade == "unemployed":
                seeking += c.count
        med, top10 = _weighted_median_and_top_share(buckets)
        pop = len(self.people) + sum(c.count for c in self.cohorts.values())
        return {
            "population": pop,
            "employed": employed,
            "seeking": seeking,
            "median_savings": med,
            "top_tenth_share": top10,
            "money_on_station": self._total_internal_money(),
            "money_in": self.money_in,
            "money_out": self.money_out,
            "loans": self._total_loans(),
            "defaults": self.defaults_total,
            "air_health": round(self.air_health, 1),
        }

    def _snapshot_month(self) -> None:
        self.monthly_reports.append({
            "day": self.day,
            "totals": self._compute_totals(),
            "prices": {gid: g.price for gid, g in self.goods.items()},
            "hires": self.hires_month,
            "layoffs": self.layoffs_month,
            "job_switches": self.job_switches_month,
            "failures": self.failures_month,
            "loans": self.loans_month,
            "defaults": self.defaults_month,
        })
        self.hires_month = self.layoffs_month = self.job_switches_month = 0
        self.illness_month = self.failures_month = self.loans_month = self.defaults_month = 0
        self.money_in_month = self.money_out_month = 0

    def _snapshot_year(self) -> None:
        sh_pop = sum(c.count for c in self.cohorts.values() if c.shareholder)
        sh_w = sum(c.money + c.deposit for c in self.cohorts.values() if c.shareholder)
        ns_pop = sum(c.count for c in self.cohorts.values() if not c.shareholder)
        ns_w = sum(c.money + c.deposit for c in self.cohorts.values() if not c.shareholder)
        vt = self.shares.vote_tally()
        self.yearly_reports.append({
            "year": self.day // 365,
            "day": self.day,
            "totals": self._compute_totals(),
            "sh_avg": sh_w // max(1, sh_pop),
            "ns_avg": ns_w // max(1, ns_pop),
            "bc_car": round(self.banks["ceres-credit"].car(), 3),
            "bu_car": round(self.banks["usna-finance"].car(), 3),
            "bc_loans": self.banks["ceres-credit"].loans,
            "bu_loans": self.banks["usna-finance"].loans,
            "bc_eq": self.banks["ceres-credit"].equity,
            "bu_eq": self.banks["usna-finance"].equity,
            "prices": {gid: g.price for gid, g in self.goods.items()},
            "peak_markups": {gid: round(g.peak_markup_bps / 100.0, 1) for gid, g in self.goods.items()},
            "wages": {eid: self.employers[eid].wage for eid in ("occator-refinery", "ceres-power", "ishaan-air-plant", "ceres-vats", "deck-housing")},
            "votes": vt,
            "wc_active": bool(self.water_contract and self.water_contract.active),
            "partners": {pid: pt.clearing_balance for pid, pt in self.partners.items()},
            "drug_deaths": self.drug_deaths_total,
            "open_biz": sum(1 for e in self.employers.values() if e.status != "failed"),
            "total_biz": len(self.employers),
        })

    def snapshot(self) -> dict[str, Any]:
        counts = {pid: 0 for pid in self.places}
        people_rows = []
        for p in self.people.values():
            if p.place in counts:
                counts[p.place] += 1
            people_rows.append({
                "id": p.id, "name": p.name, "place": p.place,
                "to": p.to, "arrives": _format_iso(self.start_dt + timedelta(minutes=p.arrive_min)) if p.arrive_min else None,
                "doing": p.doing, "employer": p.employer,
            })
        for c in self.cohorts.values():
            hp = RING_HOME_PLACE.get(c.ring)
            if hp in counts:
                counts[hp] += c.count
        dt = self.start_dt + timedelta(minutes=self.sim_minutes)
        mod, dow = dt.hour * 60 + dt.minute, dt.weekday()
        places_rows = [
            {"id": pl.id, "name": pl.name, "ring": pl.ring, "kind": pl.kind,
             "people": counts[pl.id], "open": self._is_place_open(pl.id, mod, dow)}
            for pl in self.places.values()
        ]
        emp_rows = [
            {"id": e.id, "name": e.name, "place": e.place, "staff": e.staff,
             "openings": max(0, e.target_staff - e.staff), "wage": e.wage,
             "cash": e.cash, "status": e.status}
            for e in self.employers.values()
        ]
        ship_rows = [
            {"id": sh.id, "name": sh.name, "state": sh.state, "place": sh.berth,
             "departs": _format_iso(self.start_dt + timedelta(minutes=sh.next_depart_min)) if sh.state == "docked" else None,
             "arrives": _format_iso(self.start_dt + timedelta(minutes=sh.arrive_min)) if sh.arrive_min else None,
             "crew": len(sh.crew_ids)}
            for sh in self.ships.values()
        ]
        good_rows = [
            {"id": g.id, "name": g.name, "stock": g.stock, "unit": g.unit,
             "price": g.price, "made_per_day": g.made_per_day, "used_per_day": g.used_per_day}
            for g in self.goods.values()
        ]
        return {
            "schema": 1, "time": self._current_iso(), "seed": self.seed,
            "places": places_rows, "people": people_rows, "employers": emp_rows,
            "ships": ship_rows, "goods": good_rows, "totals": self._compute_totals(),
            "cost": {
                "sim_minutes": self.sim_minutes,
                "cpu_seconds": round(self._elapsed_cpu_so_far(), 4),
                "events": self.total_events,
                "state_bytes": self.estimate_state_bytes(),
                "model_calls": 0,
            },
        }

    def person(self, person_id: str) -> dict[str, Any] | None:
        p = self.people.get(person_id)
        if p is None and person_id.startswith("grp:"):
            parts = person_id.split(":", 2)
            if len(parts) >= 2:
                p = self.promote_from_cohort(parts[1], person_id)
        if p is None:
            return None
        return {
            "id": p.id, "name": p.name, "age": p.age, "written": p.written,
            "home": p.home, "place": p.place, "to": p.to, "doing": p.doing,
            "employer": p.employer, "job_title": p.job_title, "wage": p.wage,
            "money": p.money, "deposit": p.deposit, "health": p.health,
            "ambition": p.ambition, "skills": dict(p.skills), "ties": [list(t) for t in p.ties],
            "seeking": p.seeking, "rent_arrears": p.rent_arrears, "credit_score": p.credit_score,
            "choices": [[d, r] for d, r in p.choices],
        }

    def events_since(self, seq: int, limit: int = 200) -> list[dict[str, Any]]:
        out = [ev for ev in self.events if ev["seq"] > seq]
        return out[:limit]

    # ------------------------------------------------------------------
    # Save & Load (Exact Schema v5 Round-Trip)
    # ------------------------------------------------------------------
    def estimate_state_bytes(self) -> int:
        return len(json.dumps(self.to_dict(), separators=(",", ":")).encode("utf-8"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": 5, "seed": self.seed, "start_iso": _format_iso(self.start_dt),
            "sim_minutes": self.sim_minutes, "day": self.day,
            "rng_state": json.loads(json.dumps(self.rng.getstate())),
            "event_seq": self.event_seq, "total_events": self.total_events,
            "events": list(self.events),
            "initial_rext": self.initial_rext, "initial_deposits": self.initial_deposits, "initial_loans": self.initial_loans,
            "money_in": self.money_in, "money_out": self.money_out,
            "money_in_month": self.money_in_month, "money_out_month": self.money_out_month,
            "credit_created_total": self.credit_created_total, "credit_repaid_total": self.credit_repaid_total,
            "ledger_by_reason": self.ledger_by_reason,
            "water_export_margin_month": self.water_export_margin_month,
            "last_water_royalty_per_share": self.last_water_royalty_per_share,
            "usna_finance_start_share": self.usna_finance_start_share,
            "total_population": self.total_population, "expected_population": self.expected_population,
            "births_total": self.births_total, "deaths_total": self.deaths_total, "drug_deaths_total": self.drug_deaths_total,
            "arrivals_total": self.arrivals_total, "departures_total": self.departures_total,
            "remote_share_holders": self.remote_share_holders,
            "air_health": self.air_health, "emergency_levy": self.emergency_levy,
            "council_defaults_total": self.council_defaults_total,
            "tax_rate_income_bps": self.tax_rate_income_bps, "tax_rate_profit_bps": self.tax_rate_profit_bps,
            "renew_water_agreement": self.renew_water_agreement,
            "belt_demand_wave": self.belt_demand_wave,
            "next_venture_id": self.next_venture_id, "next_cargo_id": self.next_cargo_id,
            "next_loan_id": self._next_loan_id, "ship_delay_days_total": self.ship_delay_days_total,
            "ice_pause_range": list(self.ice_pause_range) if self.ice_pause_range else None,
            "half_power_range": list(self.half_power_range) if self.half_power_range else None,
            "cut_off_earth_day": self.cut_off_earth_day, "cut_off_mars_day": self.cut_off_mars_day, "cut_off_belt_day": self.cut_off_belt_day,
            "scale": self.scale, "defaults_total": self.defaults_total, "loans_issued_total": self.loans_issued_total,
            "failures_total": self.failures_total, "restructures_total": self.restructures_total,
            "layoffs_total": self.layoffs_total, "ventures_founded_total": self.ventures_founded_total,
            "drug_shortage_months": self.drug_shortage_months,
            "water_contract": self.water_contract.__dict__ if self.water_contract else None,
            "banks": {k: v.to_dict() for k, v in self.banks.items()},
            "partners": {k: v.to_dict() for k, v in self.partners.items()},
            "cargo_in_transit": [c.to_dict() for c in self.cargo_in_transit],
            "goods": {k: v.__dict__ for k, v in self.goods.items()},
            "employers": {k: v.__dict__ for k, v in self.employers.items()},
            "owners": self.owners,
            "ships": {k: v.__dict__ for k, v in self.ships.items()},
            "cohorts": {k: [
                c.id, c.ring, c.trade, c.age_band, c.means_band, c.shareholder,
                c.count, c.employed, c.money, c.deposit, c.shares, c.serious,
                c.proxied_shares, c.proxy_company, c.rent_per_day, c.wage_per_day,
                c.bank_id, c.debt, c.drug_coverage, c.on_drugs, c.credit_score,
                c.missed_debt_months, c.default_cooldown_months,
            ] for k, c in self.cohorts.items()},
            "people": {k: {
                **{f: getattr(v, f) for f in (
                    "id", "name", "age", "written", "home", "place", "to", "depart_min", "arrive_min",
                    "doing", "employer", "money", "deposit", "skills", "ties", "ambition", "health",
                    "fed_today", "seeking", "job_title", "wage", "ship_id", "sick_days", "missed_meals",
                    "unemployed_days", "bot_payments_left", "owns_bot", "training_skill", "training_days_left",
                    "rent_arrears", "credit_score", "last_layoff_emp", "last_layoff_day",
                    "goal_peak_savings", "goal_missed_logged", "bank_id", "debt", "drug_coverage", "on_drugs", "choices",
                )},
                "routine": v.routine.__dict__,
            } for k, v in self.people.items()},
            "shares": self.shares.to_dict(),
        }

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), separators=(",", ":")), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "Simulation":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        sim = cls(seed=int(data["seed"]), start_iso=str(data["start_iso"]))
        rs = data["rng_state"]
        sim.rng.setstate((rs[0], tuple(rs[1]), rs[2]))
        for field_name in (
            "sim_minutes", "day", "event_seq", "total_events",
            "initial_rext", "initial_deposits", "initial_loans",
            "money_in", "money_out", "money_in_month", "money_out_month",
            "credit_created_total", "credit_repaid_total",
            "water_export_margin_month", "last_water_royalty_per_share", "usna_finance_start_share",
            "total_population", "expected_population", "births_total", "deaths_total", "drug_deaths_total",
            "arrivals_total", "departures_total", "remote_share_holders",
            "air_health", "emergency_levy", "council_defaults_total",
            "tax_rate_income_bps", "tax_rate_profit_bps", "renew_water_agreement",
            "belt_demand_wave", "next_venture_id", "next_cargo_id",
            "ship_delay_days_total", "cut_off_earth_day", "cut_off_mars_day", "cut_off_belt_day",
            "scale", "defaults_total", "loans_issued_total", "failures_total", "restructures_total",
            "layoffs_total", "ventures_founded_total", "drug_shortage_months",
        ):
            setattr(sim, field_name, data[field_name])
        sim._next_loan_id = int(data["next_loan_id"])
        sim.events = deque(data["events"], maxlen=EVENT_HISTORY_LIMIT)
        sim.ledger_by_reason = dict(data["ledger_by_reason"])
        sim.ice_pause_range = tuple(data["ice_pause_range"]) if data["ice_pause_range"] else None
        sim.half_power_range = tuple(data["half_power_range"]) if data["half_power_range"] else None
        sim.water_contract = WaterContract(**data["water_contract"]) if data["water_contract"] else None
        for pdef in sim.content.places.values():
            sim.places[pdef.id] = Place(
                id=pdef.id, name=pdef.name, ring=pdef.ring, kind=pdef.kind,
                open_days=pdef.open_days, open_from=pdef.open_from, open_to=pdef.open_to,
                rent_per_day=RENT_BY_PLACE.get(pdef.id, 0),
            )
        sim.banks = {k: BankState.from_dict(v) for k, v in data["banks"].items()}
        sim.partners = {k: PartnerState.from_dict(v) for k, v in data["partners"].items()}
        sim.cargo_in_transit = [CargoInTransit.from_dict(c) for c in data["cargo_in_transit"]]
        sim.goods = {k: Good(**v) for k, v in data["goods"].items()}
        sim.employers = {k: Employer(**v) for k, v in data["employers"].items()}
        sim.owners = {k: dict(v) for k, v in data["owners"].items()}
        sim.ships = {k: Ship(**v) for k, v in data["ships"].items()}
        sim.cohorts = {k: Cohort(*row) for k, row in data["cohorts"].items()}
        for k, pd in data["people"].items():
            rt = Routine(**pd["routine"])
            kw = {fk: fv for fk, fv in pd.items() if fk != "routine"}
            sim.people[k] = Person(**kw, routine=rt)
        sim.shares = ShareRegistry.from_dict(data["shares"])
        sim._pick_tracked_residents()
        return sim
