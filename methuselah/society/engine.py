"""Core deterministic SFC simulation engine for the Ceres living station (2180).

Schema v6 (see docs/economy.md, docs/history.md, docs/economy-design.md):
- Double-entry endogenous banking: Ceres Credit Union (70%) and USNA Finance
  Branch (30%, partly funded by a European interbank credit line). Every
  domestic checking (`money`) and savings (`deposit`) balance is an exact
  liability of one of the two banks. Loans create deposits, principal repayments
  destroy them, and defaults write down bank equity.
- Five off-station trading partners as totals with a closed multilateral
  clearing triangle:
    * `america`: long-life drugs (inelastic, high price), chips, ships; buys
      Ceres water (including the 2151-2181 Water Agreement).
    * `europe`: credit, clearing, insurance; makes nothing. Funds part of
      `usna-finance` and lends directly to founding-shareholder families against
      physical founding share certificates (rare foreclosures follow from debt).
    * `earth_rest`: Japanese robots, Chinese heavy goods; buys metals.
    * `mars`: food, plastics, bulk manufactures; buys propellant.
    * `belt`: metals, structural parts; buys water, food, crews.
- 10 goods with exact CargoInTransit mass balance, real voyage-time cargo lag,
  and lead-time supply-chain reorder points.
- Adaptive cost-plus markup pricing with NO 65% markup cap.
- Vacancy- and profit-driven wages, firm-sized working capital, fixed overhead
  even at 0 staff, and dual insolvency (ordinary firms die; vital monopolies
  restructure and dilute ownership).
"""

from __future__ import annotations

from dataclasses import asdict
import json
import math
import random
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .calibration import load_calibration, subval as cal_subval, val as cal_val
from .content import ContentBundle, load_content
from .economy import (
    GOOD_SPECS,
    VITAL_FIRMS,
    BankState,
    CargoInTransit,
    PartnerState,
    build_good_specs,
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
from .houses import (
    DEFAULT_EVENT_WEIGHTS,
    DEFAULT_HOUSE_COUNT,
    DEFAULT_SHARES_PER_HOUSE,
    EVENT_STANDING_GAIN,
    House,
    choose_house_action,
    default_pressure_flags,
    make_event_record,
    make_house_name,
)
from .models import Employer, Good, Person, Place, Routine, Ship
from .names import generate_age, generate_ambition, generate_name
from .port import (
    DEFAULT_MARS_EARTH_WATER_DAILY,
    DEFAULT_NON_CALL_EXPORTS_DAILY,
    DEFAULT_SHIP_CLASSES,
    PROPELLANT_MWH_PER_TONNE,
    WATER_MELT_MWH_PER_TONNE,
    PortTrafficState,
)
from .shares import TOTAL_SHARES, ShareRegistry, WaterContract

_CAL = load_calibration()
DEFAULT_START = str(cal_val("macro", "start_date"))
CONTENT_SHIP_EPOCH = "2260-08-14T00:00:00+00:00"
EVENT_HISTORY_LIMIT = 5000
MAX_CHOICES_PER_PERSON = 32
MINUTES_PER_DAY = 1440

_FAMILY_TIE_KINDS = frozenset({"mother", "father", "son", "daughter", "sibling", "partner", "spouse"})
_PATRON_TIE_KINDS = frozenset({"patron", "liaison", "broker", "supervisor", "official", "registrar", "captain", "first-mate"})
_DEBT_TIE_KINDS = frozenset({"creditor", "vendor", "client"})
_SKILL_MILESTONES = (200, 400, 600, 800)

RENT_BY_PLACE = {k: int(v["value"]) for k, v in _CAL["rents_by_place"].items()}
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

# Equity ownership of non-financial firms (America/USNA holds ~25.7% total firm equity)
FIRM_OWNERS: dict[str, dict[str, int]] = {
    "occator-refinery":       {"america": 26, "families": 59, "ceres-council": 15},
    "ceres-power":            {"america": 26, "families": 59, "ceres-council": 15},
    "ceres-vats":             {"families": 80, "ceres-council": 20},
    "wanjiru-counter":        {"person:wanjiru-lindqvist": 100},
    "ishaan-air-plant":       {"ceres-council": 100},
    "ceres-council":          {"ceres-council": 100},
    "civic-registry":         {"ceres-council": 100},
    "repair-yard":            {"person:petra-solis": 1, "families": 79, "america": 20},
    "port-office":            {"america": 35, "ceres-council": 45, "families": 20},
    "hiring-hall":            {"person:chidi-okonkwo": 1, "families": 79, "america": 20},
    "claims-exchange":        {"person:farid-mensah": 1, "america": 30, "families": 69},
    "clinic-spinning-ward":   {"families": 60, "ceres-council": 25, "america": 15},
    "deck-housing":           {"america": 40, "families": 60},
    "ring-housing":           {"america": 25, "families": 75},
    "retail-guild":           {"america": 20, "families": 80},
    "ring-builders":          {"america": 20, "families": 70, "ceres-council": 10},
    "belt-works":             {"america": 25, "families": 75},
    "ceres-academy":          {"families": 40, "ceres-council": 60},
    "ring-transit":           {"america": 20, "families": 55, "ceres-council": 25},
    "ceres-comms":            {"america": 25, "families": 55, "ceres-council": 20},
    "commons-guild":          {"families": 70, "ceres-council": 30},
    "belt-crews":             {"america": 30, "families": 70},
    "claims-houses":          {"america": 30, "families": 70},
    "emeka-bots":             {"person:emeka-sorensen": 50, "families": 50},
    "amara-couriers":         {"person:amara-ndiaye": 50, "families": 50},
    "salvage-second-thought": {"person:sanaa-haddad": 60, "families": 40},
    "shipping-lines":         {"america": 35, "families": 65},
    "ceres-credit":           {"families": 100},
    "usna-finance":           {"america": 100},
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

# Reorder lead-time days & import shares. Multi-source goods (parts) use the SAME
# share-weighted target cover in both _run_imports and _update_prices so no price ratchets!
IMPORT_PLAN = (
    # (good_id, partner_id, buyer_id, lead_days_reorder, import_share_of_daily_use)
    ("food",     "mars",       "ceres-vats",           130, 0.35),
    ("plastics", "mars",       "ceres-vats",           132, 1.00),
    ("metals",   "belt",       "repair-yard",           88, 1.00),
    ("parts",    "belt",       "repair-yard",           92, 0.40),
    ("parts",    "europe",     "repair-yard",          165, 0.30),
    ("chips",    "america",    "repair-yard",          195, 1.00),
    ("robots",   "earth_rest", "repair-yard",          195, 1.00),
    ("drugs",    "america",    "clinic-spinning-ward", 195, 1.00),
    ("medicine", "europe",     "clinic-spinning-ward", 180, 1.00),
)

PARTNER_VOYAGE = {
    "belt": (35, 65),
    "mars": (75, 105),
    "europe": (110, 145),
    "america": (120, 160),
    "earth_rest": (120, 160),
}

# Published per-unit dock handling tariffs paid to hiring-hall for actual cargo moved
DOCK_EXPORT_TARIFF = int(cal_val("macro", "dock_export_tariff"))  # scrip/t bulk ice/water/propellant outbound
DOCK_IMPORT_TARIFF = {k: int(v["dock_import_tariff"]["value"]) for k, v in _CAL["goods"].items() if int(v["dock_import_tariff"]["value"]) > 0}
DOCK_SHIP_CALL_TARIFF = int(cal_val("macro", "dock_ship_call_tariff"))  # scrip per named ship turnaround
DOCK_EQUIV_IMPORT = {k: float(v["dock_equiv_import"]["value"]) for k, v in _CAL["goods"].items() if float(v["dock_equiv_import"]["value"]) > 0.0}

# Partner anchor export prices (for gentle AR(1) terms-of-trade drift)
PARTNER_BASE_PRICES = {
    "america": {"chips": 110, "drugs": 140},
    "europe": {"medicine": 10, "parts": 34},
    "earth_rest": {"robots": 130},
    "mars": {"food": 6, "plastics": 22},
    "belt": {"metals": 32, "parts": 40},
}

PLACE_RING = {
    "old-company-decks-1": "company-decks",
    "old-company-decks-3": "company-decks",
    "inner-rings-commons": "inner",
    "middle-rings-plaza": "middle",
    "outer-rings-terrace": "outer",
    "wanjiru-counter": "inner",
    "ceres-vats": "inner",
    "clinic-spinning-ward": "middle",
    "ceres-council": "middle",
    "civic-registry": "middle",
    "docks-concourse": "company-decks",
    "port-office": "company-decks",
    "hiring-hall": "company-decks",
    "claims-exchange": "inner",
    "repair-yard": "company-decks",
    "ishaan-air-plant": "inner",
    "occator-refinery": "company-decks",
    "berths-north": "company-decks",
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
    """Deterministic SFC living-station simulation (2180, ~1.5M pop, schema v6)."""

    def __init__(
        self,
        seed: int,
        start_iso: str,
        content: ContentBundle | None = None,
        calibration: str | Path | None = None,
    ) -> None:
        self.seed = int(seed)
        self.start_dt = _parse_iso(start_iso)
        self.content = content or load_content()
        self.calibration_path: str | None = str(calibration) if calibration is not None else None
        self.cal = load_calibration(calibration)
        self.is_v2 = int(self.cal.get("schema", 1)) >= 2
        self.rent_by_ring = {k: int(v["value"]) for k, v in self.cal["rents_by_ring"].items()}
        self.rent_by_place = {k: int(v["value"]) for k, v in self.cal["rents_by_place"].items()}
        self.good_specs = build_good_specs(self.cal) if self.is_v2 else GOOD_SPECS
        self.dock_export_tariff = int(self.cal["macro"]["dock_export_tariff"]["value"])
        self.dock_ship_call_tariff = int(self.cal["macro"]["dock_ship_call_tariff"]["value"])
        self.dock_import_tariff = {
            k: int(v["dock_import_tariff"]["value"])
            for k, v in self.cal["goods"].items()
            if int(v["dock_import_tariff"]["value"]) > 0
        }
        self.dock_equiv_import = {
            k: float(v["dock_equiv_import"]["value"])
            for k, v in self.cal["goods"].items()
            if float(v["dock_equiv_import"]["value"]) > 0.0
        }
        self.partner_base_prices = (
            {
                "america": {"chips": int(self.cal["goods"]["chips"]["import_price"]["value"]), "drugs": int(self.cal["goods"]["drugs"]["import_price"]["value"])},
                "europe": {"medicine": int(self.cal["goods"]["medicine"]["import_price"]["value"]), "parts": 34},
                "earth_rest": {"robots": int(self.cal["goods"]["robots"]["import_price"]["value"])},
                "mars": {"food": int(self.cal["goods"]["food"]["import_price"]["value"]), "plastics": int(self.cal["goods"]["plastics"]["import_price"]["value"])},
                "belt": {"metals": int(self.cal["goods"]["metals"]["import_price"]["value"]), "parts": int(self.cal["goods"]["parts"]["import_price"]["value"])},
            }
            if self.is_v2
            else PARTNER_BASE_PRICES
        )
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

        # European share-collateral lending counters
        self.europe_share_loans_issued = 0
        self.foreclosures_to_europe = 0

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
        self.ship_delay_days_total = 0

        # Shock ranges & partner cutoffs
        self.ice_pause_range: tuple[int, int] | None = None
        self.half_power_range: tuple[int, int] | None = None
        self.cut_off_america_day: int | None = None
        self.cut_off_europe_day: int | None = None
        self.cut_off_mars_day: int | None = None
        self.cut_off_belt_day: int | None = None

        # Flow stats
        self.hires_month = 0
        self.layoffs_month = 0
        self.layoffs_total = 0
        self.quits_month = 0
        self.quits_total = 0
        self.job_switches_month = 0
        self.illness_month = 0
        self.failures_month = 0
        self.failures_total = 0
        self.restructures_total = 0
        self.ventures_founded_total = 0
        self.ventures_failed_total = 0
        self.hh_cargo_day = 0.0
        self.hh_cargo_ewma = 0.0
        self.hh_cargo_revenue_month = 0
        self.loans_month = 0
        self.defaults_month = 0
        self.loans_issued_total = 0
        self.defaults_total = 0
        self.drug_shortage_months = 0
        self.tax_rate_income_bps = int(self.cal["macro"]["tax_rate_income_bps"]["value"])
        self.tax_rate_profit_bps = int(self.cal["macro"]["tax_rate_profit_bps"]["value"])
        self.base_tax_rate_income_bps = self.tax_rate_income_bps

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
        self.houses: dict[str, House] = {}
        self.house_pressures: dict[str, bool] = default_pressure_flags()
        self.house_event_weights: dict[str, float] = dict(DEFAULT_EVENT_WEIGHTS)
        self.house_event_standing_gain: float = EVENT_STANDING_GAIN
        self.sponsored_events: list[dict[str, Any]] = []
        self.port_state: PortTrafficState = PortTrafficState()
        self.propellant_type: str = str(self.cal["macro"].get("propellant_type", {}).get("value", "h2o2")) if self.is_v2 else "h2o2"
        self.shares: ShareRegistry = ShareRegistry()

        self.monthly_reports: list[dict[str, Any]] = []
        self.yearly_reports: list[dict[str, Any]] = []
        self.v2_trailing_cost_day: dict[str, int] = {}
        self.v2_monthly_gdp: list[int] = []
        self.v2_monthly_inv: list[int] = []
        self.v2_monthly_cons: list[int] = []
        self.v2_inv_month: int = 0
        self.v2_cons_month: int = 0
        self.v2_exports_month: int = 0
        self.v2_imports_month: int = 0
        self.v2_venture_log: dict[str, list[int]] = {}  # vid -> [founded_day, failed_day_or_0]
        self.v2_power_contract_price: int = 5
        self.v2_power_contract_renew_day: int = 180
        self.v2_shop_sales_today: dict[str, int] = {}
        self.v2_council_decisions: int = 0
        self.council_contract_mult: float = 1.0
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
        cut_off_america_day: int | None = None,
        cut_off_europe_day: int | None = None,
        cut_off_mars_day: int | None = None,
        cut_off_belt_day: int | None = None,
        calibration: str | Path | None = None,
        port_traffic_scale: float | None = None,
    ) -> "Simulation":
        sim = cls(seed=seed, start_iso=start, calibration=calibration)
        sim.total_population = max(len(sim.content.residents), int(total_population))
        sim.expected_population = sim.total_population
        sim.scale = sim.total_population / 500.0
        sim.ice_pause_range = ice_pause_range
        sim.half_power_range = half_power_range
        sim.renew_water_agreement = renew_water_agreement
        sim.cut_off_america_day = cut_off_america_day
        sim.cut_off_europe_day = cut_off_europe_day
        sim.cut_off_mars_day = cut_off_mars_day
        sim.cut_off_belt_day = cut_off_belt_day
        indiv = max(len(sim.content.residents), min(int(residents), sim.total_population))
        sim._build_world(indiv, port_traffic_scale=port_traffic_scale)
        sim._pick_tracked_residents()
        sim.check_invariants()
        return sim

    def _build_world(self, indiv_count: int, port_traffic_scale: float | None = None) -> None:
        sc = self.scale
        pop_ratio = self.total_population / 1_500_000.0

        # 1. Places
        for pdef in self.content.places.values():
            self.places[pdef.id] = Place(
                id=pdef.id, name=pdef.name, ring=pdef.ring, kind=pdef.kind,
                open_days=pdef.open_days, open_from=pdef.open_from, open_to=pdef.open_to,
                rent_per_day=self.rent_by_place.get(pdef.id, 0),
            )

        # 2. All 11 Goods (opening stocks cover initial lead-time pipelines!)
        base_used_15m = {k: int(v["used_daily_15m"]["value"]) for k, v in self.cal["goods"].items()}
        open_days_cover = {k: int(v["open_days_cover"]["value"]) for k, v in self.cal["goods"].items()}
        for gid, name, unit, base_p, tgt_d, _partner, _vlo, _vhi, imp_p in self.good_specs:
            u = max(1, int(base_used_15m[gid] * pop_ratio))
            st = max(10, u * open_days_cover[gid])
            init_markup = 1800 if gid in ("water", "propellant", "power") else (1500 if gid == "food" else 2000)
            self.goods[gid] = Good(
                id=gid, name=name, unit=unit, stock=st, price=base_p, base_price=base_p,
                target_days=tgt_d, import_price=imp_p,
                made_per_day=u, used_per_day=u,
                start_stock=st, expected_used_per_day=u,
                unit_cost=max(1, int(base_p / (1.0 + init_markup / 10000.0))),
                markup_bps=init_markup, peak_markup_bps=init_markup,
            )

        # 3. Employers with realistic firm-sized cash, fixed capital, overhead & 70/30 bank split
        _e = self.cal["employers"]
        emp_defs = [
            ("occator-refinery",       "Occator Ice & Refinery", "occator-refinery",     "refinery", "zero-g-rigging",       None,                int(_e["occator-refinery"]["target_per_500"]["value"] * sc), int(_e["occator-refinery"]["min_per_500"]["value"] * sc), _e["occator-refinery"]["wage"]["value"], False, "ceres-credit", _e["occator-refinery"]["k_per_staff"]["value"], _e["occator-refinery"]["oh_per_staff_day"]["value"]),
            ("ceres-power",            "Ceres Solar & Fusion",   "occator-refinery",     "power",    "life-support",         None,                int(_e["ceres-power"]["target_per_500"]["value"] * sc),      int(_e["ceres-power"]["min_per_500"]["value"] * sc),      _e["ceres-power"]["wage"]["value"],      False, "usna-finance", _e["ceres-power"]["k_per_staff"]["value"],      _e["ceres-power"]["oh_per_staff_day"]["value"]),
            ("ceres-vats",             "Ceres Food Vats Co-op",  "inner-rings-commons",  "vats",     "galley-craft",         None,                int(_e["ceres-vats"]["target_per_500"]["value"] * sc),       int(_e["ceres-vats"]["min_per_500"]["value"] * sc),       _e["ceres-vats"]["wage"]["value"],       True,  "ceres-credit", _e["ceres-vats"]["k_per_staff"]["value"],       _e["ceres-vats"]["oh_per_staff_day"]["value"]),
            ("wanjiru-counter",        "Wanjiru's Counter",      "wanjiru-counter",      "food",     "galley-craft",         "wanjiru-lindqvist", 19,           2,            38, True,  "ceres-credit",  3000, 20),
            ("ishaan-air-plant",       "Ceres Air Plant",        "ishaan-air-plant",     "air",      "life-support",         None,                int(_e["ishaan-air-plant"]["target_per_500"]["value"] * sc), int(_e["ishaan-air-plant"]["min_per_500"]["value"] * sc), _e["ishaan-air-plant"]["wage"]["value"], False, "ceres-credit", _e["ishaan-air-plant"]["k_per_staff"]["value"], _e["ishaan-air-plant"]["oh_per_staff_day"]["value"]),
            ("ceres-council",          "Ceres Council",          "ceres-council",        "council",  "civic-records",        None,                int(_e["ceres-council"]["target_per_500"]["value"] * sc),    int(_e["ceres-council"]["min_per_500"]["value"] * sc),    _e["ceres-council"]["wage"]["value"],    False, "ceres-credit", _e["ceres-council"]["k_per_staff"]["value"],    _e["ceres-council"]["oh_per_staff_day"]["value"]),
            ("civic-registry",         "Civic Registry",         "civic-registry",       "registry", "civic-records",        None,                27,           6,            50, False, "ceres-credit",  5000, 15),
            ("repair-yard",            "Dockside Repair Yard",   "repair-yard",          "yard",     "hull-and-seals",       "petra-solis",       int(_e["repair-yard"]["target_per_500"]["value"] * sc),      int(_e["repair-yard"]["min_per_500"]["value"] * sc),      _e["repair-yard"]["wage"]["value"],      False, "usna-finance", _e["repair-yard"]["k_per_staff"]["value"],      _e["repair-yard"]["oh_per_staff_day"]["value"]),
            ("port-office",            "Port Authority Office",  "port-office",          "port",     "manifest-and-ledger",  None,                int(_e["port-office"]["target_per_500"]["value"] * sc),      int(_e["port-office"]["min_per_500"]["value"] * sc),      _e["port-office"]["wage"]["value"],      False, "ceres-credit", _e["port-office"]["k_per_staff"]["value"],      _e["port-office"]["oh_per_staff_day"]["value"]),
            ("hiring-hall",            "Dock Hiring Hall",       "hiring-hall",          "hiring",   "cargo-handling",       "chidi-okonkwo",     int(_e["hiring-hall"]["target_per_500"]["value"] * sc),      int(_e["hiring-hall"]["min_per_500"]["value"] * sc),      _e["hiring-hall"]["wage"]["value"],      False, "ceres-credit", _e["hiring-hall"]["k_per_staff"]["value"],      _e["hiring-hall"]["oh_per_staff_day"]["value"]),
            ("claims-exchange",        "Claims Exchange",        "claims-exchange",      "claims",   "brokerage-and-escrow", "farid-mensah",      19,           3,            56, False, "usna-finance",  8000, 20),
            ("clinic-spinning-ward",   "Spinning Ward Clinic",   "clinic-spinning-ward", "clinic",   "spin-ward-care",       None,                int(_e["clinic-spinning-ward"]["target_per_500"]["value"] * sc), int(_e["clinic-spinning-ward"]["min_per_500"]["value"] * sc), _e["clinic-spinning-ward"]["wage"]["value"], False, "ceres-credit", _e["clinic-spinning-ward"]["k_per_staff"]["value"], _e["clinic-spinning-ward"]["oh_per_staff_day"]["value"]),
            ("deck-housing",           "Old Company Decks",      "old-company-decks-3",  "housing",  "station-stewardship",  None,                27,           4,            36, False, "usna-finance", 40000, 25),
            ("ring-housing",           "Ring Housing Trust",     "middle-rings-plaza",   "housing",  "station-stewardship",  None,                int(_e["ring-housing"]["target_per_500"]["value"] * sc),     int(_e["ring-housing"]["min_per_500"]["value"] * sc),     _e["ring-housing"]["wage"]["value"],     False, "ceres-credit", _e["ring-housing"]["k_per_staff"]["value"],     _e["ring-housing"]["oh_per_staff_day"]["value"]),
            ("emeka-bots",             "Emeka Bot Rentals",      "old-company-decks-1",  "bots",     "bot-maintenance",      "emeka-sorensen",    27,           2,            50, False, "ceres-credit",  6000, 20),
            ("amara-couriers",         "Amara Couriers",         "docks-concourse",      "courier",  "courier-craft",        "amara-ndiaye",      20,           2,            40, False, "ceres-credit",  3000, 18),
            ("salvage-second-thought", "Second Thought Salvage", "berths-north",         "salvage",  "vacuum-operations",    "sanaa-haddad",      21,           2,            50, False, "ceres-credit", 12000, 25),
            ("shipping-lines",         "Ceres Shipping Lines",   "berths-north",         "shipping", "zero-g-rigging",       None,                30,           4,            48, False, "usna-finance", 25000, 25),
            ("ceres-credit",           "Ceres Credit Union",     "docks-concourse",      "credit",   "manifest-and-ledger",  None,                17,           4,            52, False, "ceres-credit",  6000, 20),
            ("usna-finance",           "USNA Finance Branch",    "port-office",          "usna",     "brokerage-and-escrow", None,                16,           4,            58, False, "usna-finance",  4000, 20),
        ]
        if self.is_v2:
            ord_defs = (
                ("retail-guild",  "Ring Retail & Cafes",    "inner-rings-commons", "retail",        "galley-craft",         "ceres-credit"),
                ("ring-builders", "Ring Builders Co-op",    "middle-rings-plaza",  "construction",  "hull-and-seals",       "usna-finance"),
                ("belt-works",    "Belt Light Works",       "old-company-decks-3", "manufacturing", "bot-maintenance",      "ceres-credit"),
                ("ceres-academy", "Ceres Schools & Lab",    "middle-rings-plaza",  "education",     "civic-records",        "ceres-credit"),
                ("ring-transit",  "Ring Transit & Lifts",   "docks-concourse",     "transit",       "courier-craft",        "ceres-credit"),
                ("ceres-comms",   "Ceres Comms & Systems",  "inner-rings-commons", "comms",         "bot-maintenance",      "usna-finance"),
                ("commons-guild", "Commons Culture & Care", "inner-rings-commons", "culture",       "station-stewardship",  "ceres-credit"),
                ("belt-crews",    "Belt Mining & Crews",    "berths-north",        "mining",        "vacuum-operations",    "usna-finance"),
                ("claims-houses", "Claims & Escrow Houses", "claims-exchange",     "finance",       "brokerage-and-escrow", "usna-finance"),
            )
            for oid, oname, oplace, okind, oskill, obid in ord_defs:
                oc = _e[oid]
                emp_defs.append((
                    oid, oname, oplace, okind, oskill, None,
                    int(round(float(oc["target_per_500"]["value"]) * sc)),
                    int(round(float(oc["min_per_500"]["value"]) * sc)),
                    int(oc["wage"]["value"]),
                    False, obid,
                    int(oc["k_per_staff"]["value"]),
                    int(oc["oh_per_staff_day"]["value"]),
                ))
        cash_by_id = {k: int(v["cash_15m"]["value"]) for k, v in _e.items()}
        debt_by_id = {k: int(v["debt_15m"]["value"]) for k, v in _e.items()}
        for eid, name, place, kind, skill, owner, tgt, mn, wage, meal, bid, k_ps, oh_ps in emp_defs:
            is_bank = kind in ("credit", "usna")
            if is_bank:
                cash = debt = 0
            elif eid in cash_by_id:
                cash = int(cash_by_id[eid] * pop_ratio)
                debt = int(debt_by_id[eid] * pop_ratio)
            else:
                cash = max(45_000, tgt * (wage + oh_ps) * 55)
                debt = max(0, tgt * wage * 20)
            fk = max(50_000, tgt * k_ps)
            oh = max(40, tgt * oh_ps)
            dep_day = max(1, fk // (int(self.cal["macro"]["depreciation_years"]["value"]) * 365))
            self.employers[eid] = Employer(
                id=eid, name=name, place=place, kind=kind, skill_id=skill, owner_id=owner,
                cash=cash, wage=wage, base_wage=wage, target_staff=max(mn, tgt), min_staff=max(1, mn),
                staff=0, status="open", includes_meal=meal,
                earth_owned_pct=FIRM_OWNERS.get(eid, {}).get("america", 0),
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

        crew_ship: dict[str, str] = {}
        for sdef in self.content.ships.values():
            for _role, pid in sdef.crew:
                if pid:
                    crew_ship[pid] = sdef.id

        # 5. Written residents (29) + generated individuals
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
                money=money, deposit=0,
                skills={s: 420 for s in rdef.skills},
                ties=[[t[0], t[1], t[2]] for t in rdef.relationships],
                ambition=amb, health=92, fed_today=0, seeking=(emp is None),
                job_title=rdef.job_title, wage=emp.wage if emp else 0,
                routine=Routine(
                    days_mask=0b0111111, work_start_hour=8, work_end_hour=16,
                    sleep_start_hour=22, sleep_end_hour=6,
                    work_place=emp.place if emp else None, home_place=home,
                ),
                ship_id=ship_id, owns_bot=(rdef.id == "emeka-sorensen"),
                bank_id=bid, debt=0, on_drugs=(rdef.age >= 50 or money >= 4000), drug_coverage=1.0,
            )
            self.people[person.id] = person
            if emp:
                emp.staff += 1

        home_choices = list(HOUSING_LADDER)
        home_weights = (44, 28, 20, 8)
        if self.is_v2:
            # Draw generated individuals proportionally from ALL 19 trades + unemployed (excluding dependents)
            emp_pool = [
                (TRADE_TO_EMPLOYER[tr], max(1, int(round(float(v["value"]) * 10))))
                for tr, v in self.cal["trade_weights"].items()
                if tr != "dependent"
            ]
        else:
            emp_pool = [
                ("occator-refinery", 14), ("ceres-power", 6), ("ishaan-air-plant", 6),
                ("ceres-vats", 17), ("repair-yard", 3), ("port-office", 7),
                ("hiring-hall", 9), ("ceres-council", 5), ("clinic-spinning-ward", 4),
                ("ring-housing", 18), (None, 11),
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
            skills = {emp.skill_id: self.rng.randint(240, 620)} if (emp and emp.skill_id) else {self.rng.choice(skill_ids): self.rng.randint(150, 420)}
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
                routine=Routine(0b0111111, 8, 16, 22, 6, emp.place if emp else None, home),
                bank_id=bid, debt=debt, on_drugs=(home == "outer-rings-terrace" and age >= 40), drug_coverage=1.0,
            )
            self.people[pid] = person
            if emp:
                emp.staff += 1

        # 6. Seed lightweight deterministic family/neighbor/coworker ties for generated residents
        # (written residents keep their authored ties intact; O(N) ring/employer bucketing)
        if self.is_v2:
            by_home: dict[str, list[str]] = {}
            by_emp: dict[str, list[str]] = {}
            for p in self.people.values():
                if not p.written:
                    by_home.setdefault(p.home, []).append(p.id)
                    if p.employer:
                        by_emp.setdefault(p.employer, []).append(p.id)
            for pid_list in by_home.values():
                ln = len(pid_list)
                if ln >= 2:
                    for j, pid in enumerate(pid_list):
                        if len(self.people[pid].ties) == 0:
                            nb = pid_list[(j + 1) % ln]
                            kind = "sibling" if (j % 5 == 0) else ("partner" if (j % 7 == 0 and self.people[pid].age >= 22) else "neighbor")
                            trust = 48 if kind in ("sibling", "partner") else self.rng.randint(15, 42)
                            self.people[pid].ties.append([nb, kind, trust])
            for eid, pid_list in by_emp.items():
                ln = len(pid_list)
                if ln >= 2:
                    for j, pid in enumerate(pid_list):
                        if len(self.people[pid].ties) < 2 and j % 3 != 0:
                            cw = pid_list[(j + 1) % ln]
                            if all(t[0] != cw for t in self.people[pid].ties):
                                kind = "rival" if (j % 11 == 0) else "colleague"
                                trust = -5 if kind == "rival" else self.rng.randint(15, 40)
                                self.people[pid].ties.append([cw, kind, trust])

        # 7. Cohorts holding the remaining population + all 60,000 founding shares
        group_pop = max(0, self.total_population - len(self.people))
        self.cohorts = build_cohorts(group_pop, TOTAL_SHARES, self.rng, cal=self.cal if self.is_v2 else None)
        for c in self.cohorts.values():
            eid = TRADE_TO_EMPLOYER.get(c.trade)
            if eid and eid in self.employers:
                self.employers[eid].staff += c.employed
        for e in self.employers.values():
            if not e.is_bank:
                e.target_staff = max(e.min_staff, e.staff)
        if self.is_v2:
            # Seed trailing full daily cost from opening unit prices so Caiani full-cost pricing starts consistent
            for fid, est_d in (
                ("ceres-power", int(2_096_000 * pop_ratio)),
                ("occator-refinery", int(4_900_000 * pop_ratio)),
                ("ceres-vats", int(11_800_000 * pop_ratio)),
                ("repair-yard", int(10_500_000 * pop_ratio)),
            ):
                if fid in self.employers:
                    self.v2_trailing_cost_day[fid] = max(1, est_d)

        # 6b. Carve 60 leading founding houses out of shareholder cohorts BEFORE bank init
        # (exact share, cash, deposit, and debt conservation; v2 only)
        if self.is_v2:
            self._init_leading_houses()

        # 7. Exact Bank & 5-Partner Initialization
        dep_by_bank = {"ceres-credit": 0, "usna-finance": 0}
        loan_by_bank = {"ceres-credit": 0, "usna-finance": 0}
        for p in self.people.values():
            dep_by_bank[p.bank_id] += p.money + p.deposit
            loan_by_bank[p.bank_id] += p.debt
        for c in self.cohorts.values():
            dep_by_bank[c.bank_id] += c.money + c.deposit
            loan_by_bank[c.bank_id] += c.debt
        for h in self.houses.values():
            dep_by_bank[h.bank_id] += h.cash + h.deposit
            loan_by_bank[h.bank_id] += h.debt
        for e in self.employers.values():
            if not e.is_bank:
                dep_by_bank[e.bank_id] += e.cash
                loan_by_bank[e.bank_id] += e.debt

        self.banks = init_banks(dep_by_bank, loan_by_bank, cal=self.cal if self.is_v2 else None)
        tot_dep = dep_by_bank["ceres-credit"] + dep_by_bank["usna-finance"]
        tot_loan = loan_by_bank["ceres-credit"] + loan_by_bank["usna-finance"]
        rext_total = self.banks["ceres-credit"].ext_reserves + self.banks["usna-finance"].ext_reserves
        eu_line = self.banks["usna-finance"].europe_credit_line
        self.partners = init_partners(
            rext_total, eu_line,
            cal=self.cal if self.is_v2 else None,
            scale_override=pop_ratio if self.is_v2 else None,
        )
        self.initial_rext = rext_total
        self.initial_deposits = tot_dep
        self.initial_loans = tot_loan
        self.usna_finance_start_share = round(self.banks["usna-finance"].deposits / max(1, tot_dep), 4)

        # 8. Founding shares (60,000 certs) & 2151-2181 Water Agreement (with America!)
        if self.is_v2:
            ts = float(port_traffic_scale) if port_traffic_scale is not None else float(self.cal["macro"].get("port_traffic_scale", {}).get("value", 1.0))
            self.port_state = PortTrafficState(traffic_scale=max(0.0, ts))
        self.hh_cargo_ewma = 1_100_000.0 * pop_ratio
        self.shares = ShareRegistry.from_cohorts(self.cohorts, TOTAL_SHARES)
        # Move the 60 leading houses' carved shares into the ShareRegistry cleanly
        if self.houses:
            self._register_house_shares()
        self.water_contract = WaterContract(
            id="water-agreement-2151",
            seller="occator-refinery",
            buyer="america",
            yearly_quota=int(self.cal["macro"]["water_contract_quota_yearly"]["value"] * pop_ratio),
            fixed_price=int(self.cal["macro"]["water_contract_price"]["value"]),
            start_day=-30 * 365,
            end_day=int(self.cal["macro"]["water_contract_days"]["value"]),  # 2181-08-14
            active=True,
        )

        # Apply optional day-0 cutoffs
        for pid, cday in (("america", self.cut_off_america_day), ("europe", self.cut_off_europe_day),
                          ("mars", self.cut_off_mars_day), ("belt", self.cut_off_belt_day)):
            if cday == 0:
                self.cut_off_partner(pid)

        self._emit(
            "opening", "ceres-council", [], ["ceres-council", "ceres-credit", "usna-finance"],
            f"Ceres opens 2180-08-14 with {self.total_population:,} residents, "
            f"{self.usna_finance_start_share:.0%} USNA finance share (partly funded by Europe), and {self.water_contract.yearly_quota / 1e6:.0f}M t/yr Water Agreement with America.",
        )

    def _pick_tracked_residents(self) -> None:
        preferred = ["tunde-bhatt", "wanjiru-lindqvist", "emeka-sorensen", "adaeze-rao", "ishaan-okafor"]
        self.tracked_ids = [pid for pid in preferred if pid in self.people]
        for pid in self.tracked_ids:
            self.tracked_logs[pid] = []

    def cut_off_partner(self, partner_id: str) -> None:
        p = self.partners.get(partner_id)
        if not p or p.cut_off:
            return
        p.cut_off = True
        p.cut_off_day = self.day
        self._emit("trade", "port-office", [], ["port-office", "occator-refinery"], f"{p.name} halted trade and credit with Ceres.")

    def restore_partner(self, partner_id: str) -> None:
        p = self.partners.get(partner_id)
        if not p or not p.cut_off:
            return
        p.cut_off = False
        self._emit("trade", "port-office", [], ["port-office", "occator-refinery"], f"{p.name} reopened trade and credit with Ceres.")

    # ------------------------------------------------------------------
    # Exact SFC Double-Entry Money & Credit Primitives
    # ------------------------------------------------------------------
    def _acct_bank_id(self, acct: str) -> str:
        if acct in self.banks:
            return acct
        if acct.startswith("cohort:"):
            return self.cohorts[acct[7:]].bank_id
        if acct.startswith("house:"):
            return self.houses[acct[6:]].bank_id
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
        if acct.startswith("house:"):
            h = self.houses.get(acct[6:])
            return h.cash if h else 0
        if acct in self.people:
            return self.people[acct].money
        if acct in self.employers:
            return self.employers[acct].cash
        return 0

    def _adjust_deposit_field(self, acct: str, delta: int) -> None:
        if acct.startswith("cohort:"):
            self.cohorts[acct[7:]].money += delta
        elif acct.startswith("house:"):
            self.houses[acct[6:]].cash += delta
        elif acct in self.people:
            self.people[acct].money += delta
        elif acct in self.employers:
            self.employers[acct].cash += delta

    def _transfer(self, payer: str, payee: str, amount: int, reason: str, allow_overdraft: bool = False) -> int:
        if amount <= 0 or payer == payee:
            return 0
        p_part, y_part = payer in self.partners, payee in self.partners
        p_bank, y_bank = payer in self.banks, payee in self.banks

        if p_part and y_part:
            self.partners[payer].clearing_balance -= amount
            self.partners[payee].clearing_balance += amount
            self.ledger_by_reason[reason] = self.ledger_by_reason.get(reason, 0) + amount
            return amount

        if p_part:
            amt = amount
        elif p_bank:
            amt = amount if allow_overdraft else min(amount, max(0, self.banks[payer].equity))
        else:
            avail = self._get_spendable(payer)
            amt = amount if allow_overdraft else min(amount, max(0, avail))
        if amt <= 0:
            return 0

        if p_part:
            self.partners[payer].clearing_balance -= amt
            pb = self._acct_bank_id(payee)
            self.banks[pb].ext_reserves += amt
            if y_bank:
                self.banks[pb].equity += amt
            else:
                self._adjust_deposit_field(payee, amt)
                self.banks[pb].deposits += amt
            self.money_in += amt
            self.money_in_month += amt
        elif y_part:
            pb = self._acct_bank_id(payer)
            if p_bank:
                self.banks[pb].equity -= amt
            else:
                self._adjust_deposit_field(payer, -amt)
                self.banks[pb].deposits -= amt
            self.banks[pb].ext_reserves -= amt
            self.partners[payee].clearing_balance += amt
            self.money_out += amt
            self.money_out_month += amt
        else:
            b_pay = self._acct_bank_id(payer)
            b_rec = self._acct_bank_id(payee)
            if p_bank:
                self.banks[b_pay].equity -= amt
            else:
                self._adjust_deposit_field(payer, -amt)
                self.banks[b_pay].deposits -= amt
            if y_bank:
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
        elif borrower.startswith("house:"):
            h = self.houses[borrower[6:]]
            h.debt += amount
            h.cash += amount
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
        elif borrower.startswith("house:"):
            obj_h = self.houses[borrower[6:]]
            debt = obj_h.debt
            if allow_savings and obj_h.cash < min(amount, debt) and obj_h.deposit > 0:
                pull = min(obj_h.deposit, min(amount, debt) - obj_h.cash)
                obj_h.deposit -= pull
                obj_h.cash += pull
            avail = max(0, obj_h.cash)
            obj = None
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
        elif borrower.startswith("house:"):
            h = self.houses[borrower[6:]]
            h.cash -= paid
            h.debt -= paid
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
        if amount <= 0:
            return 0
        if borrower.startswith("cohort:"):
            debt = self.cohorts[borrower[7:]].debt
        elif borrower.startswith("house:"):
            debt = self.houses[borrower[6:]].debt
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
        elif borrower.startswith("house:"):
            self.houses[borrower[6:]].debt -= wo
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

    def _issue_europe_share_loan(self, c: Cohort, amount: int, pledge_qty: int) -> int:
        """European bank lends to a founding-shareholder family against share certificate collateral."""
        if self.partners["europe"].cut_off or amount <= 0 or pledge_qty <= 0:
            return 0
        avail = c.shares - c.collateral_shares
        take_sh = min(pledge_qty, avail)
        if take_sh <= 0:
            return 0
        self._transfer("europe", c.account_id, amount, "europe-share-loan")
        c.europe_debt += amount
        c.collateral_shares += take_sh
        self.partners["europe"].trade_credit_net += amount
        self.europe_share_loans_issued += 1
        return amount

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
            shares=0, serious=serious, rent_per_day=self.rent_by_ring.get(ring, 17),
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
        eu_debt_share = (src.europe_debt * take) // src.count
        col_share = (src.collateral_shares * take) // src.count
        emp_share = (src.employed * take) // src.count

        if src.bank_id != dst.bank_id:
            sb, db = self.banks[src.bank_id], self.banks[dst.bank_id]
            dep_move = m_share + d_share
            sb.deposits -= dep_move
            db.deposits += dep_move
            sb.ext_reserves -= dep_move
            db.ext_reserves += dep_move
            if debt_share > 0:
                sb.loans -= debt_share
                db.loans += debt_share
                sb.ext_reserves += debt_share
                db.ext_reserves -= debt_share

        src.count -= take
        src.employed = max(0, src.employed - emp_share)
        src.money -= m_share
        src.deposit -= d_share
        src.debt -= debt_share
        src.europe_debt -= eu_debt_share
        src.collateral_shares -= col_share

        dst.count += take
        if dst.trade != "unemployed":
            dst.employed += take
        dst.money += m_share
        dst.deposit += d_share
        dst.debt += debt_share
        dst.europe_debt += eu_debt_share
        dst.collateral_shares += col_share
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
        for bid in ("ceres-credit", "usna-finance"):
            dep = ln = 0
            for p in self.people.values():
                if p.bank_id == bid:
                    dep += p.money + p.deposit
                    ln += p.debt
            for c in self.cohorts.values():
                if c.bank_id == bid:
                    dep += c.money + c.deposit
                    ln += c.debt
            for h in self.houses.values():
                if h.bank_id == bid:
                    dep += h.cash + h.deposit
                    ln += h.debt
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

        rext_tot = self.banks["ceres-credit"].ext_reserves + self.banks["usna-finance"].ext_reserves
        part_tot = sum(p.clearing_balance for p in self.partners.values())
        if rext_tot + part_tot != 0:
            raise AssertionError(f"External clearing broken: R_ext({rext_tot}) + partners({part_tot}) = {rext_tot + part_tot}")
        if rext_tot != self.initial_rext + self.money_in - self.money_out:
            raise AssertionError(f"R_ext flow mismatch: {rext_tot} != init({self.initial_rext}) + in({self.money_in}) - out({self.money_out})")

        for p in self.people.values():
            if p.money < 0 or p.deposit < 0 or p.debt < 0:
                raise AssertionError(f"Negative balance for {p.id}")
        for c in self.cohorts.values():
            if c.count < 0 or c.money < 0 or c.deposit < 0 or c.debt < 0 or c.shares < 0 or c.europe_debt < 0:
                raise AssertionError(f"Negative cohort {c.id}")
        pop = len(self.people) + sum(c.count for c in self.cohorts.values())
        if pop != self.expected_population:
            raise AssertionError(f"Population mismatch: {pop} != {self.expected_population}")

        git_by_good: dict[str, int] = {}
        for cg in self.cargo_in_transit:
            if cg.direction == "import":
                git_by_good[cg.good] = git_by_good.get(cg.good, 0) + cg.qty
        for gid, g in self.goods.items():
            if g.stock < 0:
                raise AssertionError(f"Negative stock for {gid}: {g.stock}")
            if git_by_good.get(gid, 0) != g.in_transit_in:
                raise AssertionError(f"GIT mismatch for {gid}")
            lhs = g.stock + g.in_transit_in
            rhs = g.start_stock + g.produced_total + g.ordered_import_total - g.consumed_total - g.shipped_export_total
            if lhs != rhs:
                raise AssertionError(f"Mass balance broken for {gid}: lhs={lhs} rhs={rhs}")

        self.shares.check_invariants(TOTAL_SHARES)

    # ------------------------------------------------------------------
    # Events, Choices & Lazy Promotion
    # ------------------------------------------------------------------
    def _current_iso(self) -> str:
        return _format_iso(self.start_dt + timedelta(minutes=self.sim_minutes))

    def _emit(self, kind: str, place: str, people: list[str], employers: list[str], text: str) -> None:
        self.event_seq += 1
        self.total_events += 1
        self.events.append({
            "seq": self.event_seq, "time": self._current_iso(), "kind": kind,
            "place": place, "people": people, "employers": employers, "text": " ".join(text.split()),
        })

    def _note_choice(self, p: Person, reason: str, tag: str = "") -> None:
        p.choices_total += 1
        p.choices.append([self.day, reason])
        if len(p.choices) > MAX_CHOICES_PER_PERSON:
            del p.choices[0]
        if p.id in self.tracked_logs and tag != "owner-draw" and len(self.tracked_logs[p.id]) < 32:
            self.tracked_logs[p.id].append(f"Day {self.day}: {reason}")

    def _gain_skill(self, p: Person, sid: str, base_gain: int, mentor_name: str | None = None, source: str = "work") -> int:
        """Fast onboarding below 420 (employable in months, 400 in ~1 yr w/ mentor), slow mastery tail 600-1000."""
        cur = p.skills.get(sid, 0)
        if cur >= 1000 or base_gain <= 0:
            return 0
        if cur < 420:
            # Smooth linear taper down to the exact tail junction (0.458 at cur=420)
            factor = 2.65 - 2.192 * (cur / 420.0)
        else:
            factor = max(0.075, (1.0 - cur / 1055.0) ** 1.55)
        gain = max(1, int(round(base_gain * factor))) if (cur < 840 or self.rng.random() < factor * 2.75) else 0
        if gain <= 0:
            return 0
        nxt = min(1000, cur + gain)
        p.skills[sid] = nxt
        for m in _SKILL_MILESTONES:
            if cur < m <= nxt:
                sname = self.content.skills[sid].name if sid in self.content.skills else sid
                tail = f", guided by {mentor_name}" if mentor_name else ""
                self._note_choice(p, f"Reached {m} in {sname} through {source}{tail}.", tag="skill")
                break
        return nxt - cur

    def _pick_training_skill(self, p: Person) -> tuple[str | None, str]:
        """Choose a trade for a real reason (job, tied person's trade, existing craft, or best opening)."""
        # 1. Deepen current job's trade (if not yet certified or below mastery)
        if p.employer and p.employer in self.employers:
            esid = self.employers[p.employer].skill_id
            if esid and esid in self.content.skills and (p.skills.get(esid, 0) < 650 or f"{esid}:journeyman" not in p.certs):
                return esid, f"current job at {self.employers[p.employer].name}"
        # 2. A tied family member/patron/mentor's trade
        for t in p.ties:
            tid = str(t[0])
            other = self.people.get(tid)
            if other and other.employer and other.employer in self.employers and int(t[2]) >= 20:
                osid = self.employers[other.employer].skill_id
                if osid and osid in self.content.skills and p.skills.get(osid, 0) < 420:
                    return osid, f"{other.name}'s trade ({t[1]})"
        # 3. Stick with strongest existing trade (avoid cycling through unrelated trades)
        if p.skills:
            best_sid, best_lvl = max(p.skills.items(), key=lambda kv: kv[1])
            if best_sid in self.content.skills and best_lvl < 750:
                return best_sid, "existing trade"
        # 4. Otherwise pick the best-paying open employer's trade
        open_best = [
            e for e in self.employers.values()
            if e.status == "open" and not e.is_bank and e.staff < e.target_staff and e.skill_id in self.content.skills
        ]
        if open_best:
            e = max(open_best, key=lambda x: x.wage)
            return e.skill_id, f"openings at {e.name} ({e.wage} scrip/shift)"
        return None, ""

    def promote_from_cohort(self, cohort_id: str, person_id: str) -> Person | None:
        if person_id in self.people:
            return self.people[person_id]
        c = self.cohorts.get(cohort_id)
        if not c or c.count <= 0:
            return None
        money, dep, debt = c.money // c.count, c.deposit // c.count, c.debt // c.count
        c.money -= money
        c.deposit -= dep
        c.debt -= debt
        c.count -= 1
        if c.employed > 0:
            c.employed = max(0, c.employed - 1)
        got_share = 0
        if c.shares > 0 and self.shares.split_out_one(c.account_id, person_id) is not None:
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
        # Losing European ship insurance raises delay/disruption risk!
        ins_pen = 0.14 if self.partners["europe"].cut_off else 0.0
        if self.rng.random() < ((0.14 if inbound else 0.12) + ins_pen):
            d = self.rng.randint(2, 9 if self.partners["europe"].cut_off else 7)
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
        if not self.partners["america"].cut_off and sh.id in ("cinnabar-express", "veridian-loop"):
            bf = self._transfer("america", "port-office", int(self.cal["macro"]["usna_berth_fee"]["value"]), "berth-fee")
            self.employers["port-office"].revenue_month += bf
        # Named ship berth turnaround handled by hiring-hall dock crews
        hh = self.employers["hiring-hall"]
        if hh.status != "failed" and self.employers["port-office"].status != "failed":
            paid_dc = self._transfer("port-office", "hiring-hall", self.dock_ship_call_tariff, "dock-handling")
            self.employers["port-office"].cost_month += paid_dc
            hh.revenue_month += paid_dc
            self.hh_cargo_revenue_month += paid_dc
            self.hh_cargo_day += 2500.0
        if sh.id == "second-thought" and not self.partners["belt"].cut_off:
            salv = self.rng.randint(18, 45)
            self._produce_good("parts", salv)
            if sh.voyages_done % 2 == 0:
                self._emit("salvage", sh.berth, [], ["salvage-second-thought"], f"{sh.name} returned with {salv} salvaged parts.")

    # ------------------------------------------------------------------
    # Daily Loop
    # ------------------------------------------------------------------
    def _is_ice_export_paused(self) -> bool:
        return bool(self.ice_pause_range and self.ice_pause_range[0] <= self.day <= self.ice_pause_range[1])

    def _is_half_power(self) -> bool:
        return bool(self.half_power_range and self.half_power_range[0] <= self.day <= self.half_power_range[1])

    def _tick_day(self, dow: int) -> None:
        for pid, cday in (("america", self.cut_off_america_day), ("europe", self.cut_off_europe_day),
                          ("mars", self.cut_off_mars_day), ("belt", self.cut_off_belt_day)):
            if cday is not None and self.day == cday:
                self.cut_off_partner(pid)

        # Water Agreement expiry / renewal on 2181-08-14 (day 365)
        if self.water_contract and self.water_contract.active and self.day >= self.water_contract.end_day:
            if self.renew_water_agreement and not self.partners["america"].cut_off:
                self.water_contract.end_day += 10 * 365
                self.water_contract.renewed = True
                self.water_contract.called_this_year = 0
                self._emit("contract", "ceres-council", [], ["occator-refinery", "ceres-council"], "Ceres and America renewed the Water Agreement for ten years at 18 scrip/t.")
            else:
                self.water_contract.active = False
                self._emit("contract", "ceres-council", [], ["occator-refinery", "ceres-council"], "The 2151 Water Agreement expired; American buyers now face market water prices.")
        elif self.water_contract and self.water_contract.active and self.day % 365 == 0:
            self.water_contract.called_this_year = 0

        for g in self.goods.values():
            g.made_today = g.used_today = 0
            g.shortage_today = False
        for e in self.employers.values():
            e.revenue_today = e.payroll_today = 0
        self.hh_cargo_day = 0.0
        self.v2_shop_sales_today.clear()

        if self.day % 30 == 0:
            # Persistent AR(1) random walk so seeds diverge in real Belt boom/slump cycles
            self.belt_demand_wave = max(0.62, min(1.38, 0.84 * self.belt_demand_wave + 0.16 + self.rng.uniform(-0.14, 0.14)))
            # Occasional partner export price drift around anchor
            for pid, base_map in self.partner_base_prices.items():
                pt = self.partners[pid]
                if pt.cut_off:
                    continue
                for gid, bp in base_map.items():
                    cur = pt.export_prices.get(gid, bp)
                    if gid == "drugs":
                        # American drug monopoly nudges prices upward slowly when trade is open
                        if self.rng.random() < 0.25:
                            pt.export_prices[gid] = min(int(bp * 1.45), cur + self.rng.randint(1, 3))
                    elif self.rng.random() < 0.20:
                        step = self.rng.choice((-1, 1)) if bp >= 10 else 0
                        lo, hi = max(1, int(bp * 0.82)), max(bp + 1, int(bp * 1.25))
                        pt.export_prices[gid] = max(lo, min(hi, cur + step))
            # Occasional equipment wear / outage shock on a major plant
            if self.rng.random() < float(self.cal["demographics_and_dynamics"]["equipment_wear_shock_prob_monthly"]["value"]):
                candidates = [
                    self.employers[eid] for eid in ("occator-refinery", "ceres-power", "ceres-vats", "repair-yard", "ishaan-air-plant")
                    if eid in self.employers and self.employers[eid].status != "failed"
                ]
                if candidates:
                    hit = self.rng.choice(candidates)
                    drop = self.rng.randint(6, 15)
                    hit.equipment_health = max(55, hit.equipment_health - drop)
                    self._emit("equipment", hit.place, [], [hit.id], f"Equipment fault at {hit.name} cut condition to {hit.equipment_health}%.")

        self._settle_arriving_cargo()
        self._run_production_and_trade()
        self._run_council_and_air()

        tg = time.perf_counter()
        self._run_cohorts_day(dow)
        self.group_cpu_seconds += time.perf_counter() - tg

        ti = time.perf_counter()
        self._run_residents_day(dow)
        self.indiv_cpu_seconds += time.perf_counter() - ti

        # Smooth rolling 30-day dock workload from actual cargo moved today
        self.hh_cargo_ewma = (self.hh_cargo_ewma * 29.0 + self.hh_cargo_day) / 30.0

        self._run_imports()
        self._run_labor_market()
        self._update_prices()

        if self.day % 30 == 0:
            self._run_monthly_accounting_and_dividends()
            self._run_monthly_credit_and_banks()
            if self.is_v2:
                emp_p = sum(c.employed for c in self.cohorts.values()) + sum(1 for p in self.people.values() if p.employer)
                un_p = sum(c.count for c in self.cohorts.values() if c.trade == "unemployed")
                ur_p = un_p / max(1, emp_p + un_p)
                hh_e = self.employers["hiring-hall"]
                yd_e = self.employers["repair-yard"]
                self.port_state.update_monthly_attractiveness(
                    prop_price=self.goods["propellant"].price,
                    prop_base_price=self.goods["propellant"].base_price,
                    dock_staff=hh_e.staff, dock_target=max(1, hh_e.target_staff),
                    yard_staff=yd_e.staff, yard_target=max(1, yd_e.target_staff),
                    yard_health=yd_e.equipment_health,
                    unemp_rate=ur_p, air_health=self.air_health,
                    prop_type=self.propellant_type,
                    power_price_mwh=self.v2_power_contract_price,
                )
                self._run_monthly_council_budget()
            self._run_monthly_cohort_life()
            if self.is_v2 and self.houses:
                self._run_monthly_houses()
            self._run_monthly_shares_and_proxies()
            self._run_monthly_drugs_and_health()
            self._run_monthly_demographics()
            self._run_monthly_business_dynamics()
            self._snapshot_month()

        if self.day % 365 == 0:
            self._run_yearly_aging_and_inheritance()
            self._snapshot_year()

        for g in self.goods.values():
            if g.shortage_today:
                g.shortage_days += 1

    # ------------------------------------------------------------------
    # Cargo in Transit, 5-Partner Clearing Triangle & Imports/Exports
    # ------------------------------------------------------------------
    def _dispatch_import(self, partner_id: str, good_id: str, qty: int, buyer_id: str) -> int:
        p = self.partners[partner_id]
        # Europe cut off freezes clearing & ship insurance -> halts new cross-station orders!
        if p.cut_off or self.partners["europe"].cut_off or qty <= 0:
            return 0
        cap = p.supply_cap_daily.get(good_id, 0) * 14
        q = min(qty, max(0, cap))
        if q <= 0:
            return 0
        unit_p = p.export_prices.get(good_id, self.goods[good_id].import_price)
        val = q * unit_p
        upfront = (val * 30) // 100
        if self._get_spendable(buyer_id) < upfront:
            q = self._get_spendable(buyer_id) // max(1, (unit_p * 30) // 100)
            if q <= 0:
                return 0
            val = q * unit_p
            upfront = (val * 30) // 100
        spec = next(row for row in self.good_specs if row[0] == good_id)
        vlo, vhi = PARTNER_VOYAGE.get(partner_id, (spec[6], spec[7]))
        voy = self.rng.randint(vlo, vhi)
        if self.rng.random() < float(self.cal["demographics_and_dynamics"]["bulk_voyage_delay_prob"]["value"]):
            delay = self.rng.randint(5, 18)
            voy += delay
            self.ship_delay_days_total += delay
        paid = self._transfer(buyer_id, partner_id, upfront, f"import-{good_id}-deposit")
        cg = CargoInTransit(
            id=self.next_cargo_id, partner=partner_id, direction="import", good=good_id,
            qty=q, unit_price=unit_p, contract_value=val, paid_on_dispatch=paid,
            depart_day=self.day, arrive_day=self.day + voy, firm_id=buyer_id,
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
        europe_down = self.partners["europe"].cut_off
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
                    emp.cost_month += cg.contract_value
                if self.is_v2:
                    self.v2_imports_month += cg.contract_value
                if not europe_down:
                    paid = self._transfer(cg.firm_id, cg.partner, rem_due, f"import-{cg.good}-settle")
                    if paid < rem_due and emp and not emp.is_bank:
                        short = rem_due - paid
                        bank = self.banks[emp.bank_id]
                        if bank.status != "receivership" and self._issue_loan(bank.id, emp.id, short) == short:
                            self._transfer(emp.id, cg.partner, short, f"import-{cg.good}-settle")
                # Charge dock handling fee to importer by ACTUAL cargo arrived
                hh = self.employers["hiring-hall"]
                if hh.status != "failed" and emp:
                    imp_t = self.dock_import_tariff.get(cg.good, 4)
                    fee = cg.qty * imp_t
                    if fee > 0:
                        paid_h = self._transfer(cg.firm_id, "hiring-hall", fee, "dock-handling")
                        emp.cost_month += paid_h
                        hh.revenue_month += paid_h
                        self.hh_cargo_revenue_month += paid_h
                    self.hh_cargo_day += cg.qty * self.dock_equiv_import.get(cg.good, 1.0)
            else:
                rem_due = max(0, cg.contract_value - cg.paid_on_dispatch)
                emp = self.employers.get(cg.firm_id)
                if emp:
                    emp.receivables = max(0, emp.receivables - rem_due)
                if europe_down:
                    # Clearing frozen: cannot settle balance until Europe reopens
                    p.trade_credit_net += rem_due
                elif p.clearing_balance < -p.credit_limit and not cg.is_treaty:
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

    def _import_cover_params(self, gid: str) -> tuple[float, int]:
        """Single shared share-weighted target cover formula for BOTH _run_imports and _update_prices."""
        g = self.goods[gid]
        rows = [row for row in IMPORT_PLAN if row[0] == gid]
        if not rows:
            return 0.0, g.target_days
        total_share = sum(row[4] for row in rows)
        imp_frac = min(1.0, total_share)
        w_voy = sum(((PARTNER_VOYAGE[row[1]][0] + PARTNER_VOYAGE[row[1]][1]) / 2.0) * row[4] for row in rows) / max(0.01, total_share)
        return imp_frac, g.target_days + int(w_voy * imp_frac)

    def _run_imports(self) -> None:
        if self.partners["europe"].cut_off or self.day % 14 != 1:
            return
        in_flight: dict[str, int] = {}
        for cg in self.cargo_in_transit:
            if cg.direction == "import":
                in_flight[cg.good] = in_flight.get(cg.good, 0) + cg.qty
        by_good: dict[str, list[tuple[str, str, str, int, float]]] = {}
        for row in IMPORT_PLAN:
            by_good.setdefault(row[0], []).append(row)
        for gid, rows in by_good.items():
            g = self.goods[gid]
            imp_frac, target_cover = self._import_cover_params(gid)
            if imp_frac <= 0.0:
                continue
            open_rows = [r for r in rows if not self.partners[r[1]].cut_off]
            if not open_rows:
                continue
            # Target slightly above target_cover so biweekly cadence averages right around target_cover (no price ratchet!)
            demand_d = max(g.used_per_day, g.expected_used_per_day // 2)
            reorder_pt = max(100, int(demand_d * (target_cover + 6)))
            cur_eff = g.stock + in_flight.get(gid, 0)
            if cur_eff < reorder_pt:
                gap = reorder_pt - cur_eff
                total_want = max(int(demand_d * 14 * imp_frac), min(int(demand_d * 28 * imp_frac), gap))
                open_share = sum(r[4] for r in open_rows)
                for _gid, pid, buyer_id, _lead, sh in open_rows:
                    part_want = max(1, int(total_want * (sh / max(0.01, open_share))))
                    actual_buyer = buyer_id
                    emp_b = self.employers[buyer_id]
                    # Second route for air-critical parts: if repair-yard is failed/broke, Council imports directly!
                    if gid == "parts" and (emp_b.status == "failed" or self._get_spendable(buyer_id) < (part_want * self.goods[gid].import_price * 30) // 100):
                        council = self.employers["ceres-council"]
                        need_dep = (part_want * self.goods[gid].import_price * 30) // 100
                        if council.cash < need_dep and self.banks["ceres-credit"].status != "receivership":
                            self._issue_loan("ceres-credit", "ceres-council", max(5_000_000, need_dep - council.cash))
                        actual_buyer = "ceres-council"
                        self._emit("air", "port-office", [], ["ceres-council", "repair-yard"], f"Council stepped in to order {part_want:,} air-critical parts from {pid}.")
                    elif emp_b.status == "failed":
                        continue
                    self._dispatch_import(pid, gid, part_want, actual_buyer)

    def _dispatch_export(self, partner_id: str, good_id: str, qty: int, price: int, seller_id: str, is_treaty: bool = False) -> int:
        p = self.partners[partner_id]
        if p.cut_off or self.partners["europe"].cut_off or qty <= 0:
            return 0
        g = self.goods[good_id]
        taken = min(qty, g.stock)
        if taken < qty:
            g.shortage_today = True
        if taken <= 0:
            return 0
        g.stock -= taken
        g.used_today += taken
        g.shipped_export_total += taken
        val = taken * price
        upfront = (val * 30) // 100
        paid = self._transfer(partner_id, seller_id, upfront, f"export-{good_id}-deposit")
        voy_lo, voy_hi = PARTNER_VOYAGE.get(partner_id, (75, 105))
        voy = self.rng.randint(voy_lo, voy_hi)
        if self.rng.random() < float(self.cal["demographics_and_dynamics"]["bulk_voyage_delay_prob"]["value"]):
            delay = self.rng.randint(5, 18)
            voy += delay
            self.ship_delay_days_total += delay
        cg = CargoInTransit(
            id=self.next_cargo_id, partner=partner_id, direction="export", good=good_id,
            qty=taken, unit_price=price, contract_value=val, paid_on_dispatch=paid,
            depart_day=self.day, arrive_day=self.day + voy,
            firm_id=seller_id, is_treaty=is_treaty,
        )
        self.next_cargo_id += 1
        self.cargo_in_transit.append(cg)
        emp = self.employers[seller_id]
        emp.receivables += (val - paid)
        emp.revenue_today += val
        emp.revenue_month += val
        p.exports_to_partner_total += val
        # Charge dock handling fee to exporter by ACTUAL tonnes shipped
        if self.is_v2:
            self.v2_exports_month += val
        hh = self.employers["hiring-hall"]
        if hh.status != "failed" and good_id in ("water", "propellant"):
            fee = taken * self.dock_export_tariff
            paid_h = self._transfer(seller_id, "hiring-hall", fee, "dock-handling")
            emp.cost_month += paid_h
            hh.revenue_month += paid_h
            self.hh_cargo_revenue_month += paid_h
            self.hh_cargo_day += float(taken)
        if good_id in ("water", "propellant"):
            p.bulk_tonnes_shipped += taken
            self.water_export_margin_month += max(0, taken * (price - g.unit_cost))
        return taken

    def _run_production_and_trade(self) -> None:
        # 2. Match Mars multilateral clearing cleanly to balanced steady-state trade
        # Keep partner-to-partner clearing strictly within payer's credit limit (fixes -10B earth_rest leak!)
        if not self.partners["europe"].cut_off:
            for pid in ("mars", "belt"):
                pt = self.partners[pid]
                payer = "america" if pid == "mars" else "earth_rest"
                pp = self.partners[payer]
                if not pt.cut_off and not pp.cut_off and pt.earth_trade_daily != 0:
                    if pt.earth_trade_daily > 0:
                        # Throttle multilateral payment if payer is deep in deficit vs clearing limit
                        mult = pp.credit_tightness()
                        if pt.clearing_balance > pt.credit_limit // 2:
                            mult *= 0.5
                        amt = int(pt.earth_trade_daily * mult)
                        if amt > 0:
                            self._transfer(payer, pid, amt, f"tri-{pid}-{payer}")
                    else:
                        # Signed reverse flow: Mars buys Belt ore & American goods to balance food exports
                        mult = pt.credit_tightness()
                        amt = int(-pt.earth_trade_daily * mult)
                        if amt > 0:
                            self._transfer(pid, "america", (amt * 40) // 100, "tri-america-mars")
                            if not self.partners["belt"].cut_off:
                                self._transfer(pid, "belt", amt - (amt * 40) // 100, "tri-belt-mars")

        # 2. Power generation (collects industrial power bills from Occator & Vats too!)
        pw_emp, pw_g = self.employers["ceres-power"], self.goods["power"]
        if pw_emp.status != "failed" and pw_emp.staff > 0:
            cap = int(pw_emp.staff * float(self.cal["productivity"]["power_units_per_worker_day"]["value"]))
            if self._is_half_power():
                cap //= 2
            load_noise = 0.96 + self.rng.random() * 0.08
            target_stk = max(1, int(pw_g.used_per_day * pw_g.target_days * load_noise))
            want_p = max(0, int(pw_g.used_per_day * load_noise + (target_stk - pw_g.stock) / 2.4))
            made_p = min(cap, want_p)
            self._produce_good("power", made_p)
            if made_p > 0:
                norm_p = max(made_p, pw_g.expected_used_per_day // 2)
                if self.is_v2:
                    # 1 unit = 1 MWh: full normal cost per MWh across all buyers (no //2 subsidy hack on v2)
                    tc = self.v2_trailing_cost_day.get("ceres-power", 0)
                    eff_u = max(1, norm_p)
                    pw_g.unit_cost = max(4, (tc + eff_u // 2) // eff_u) if tc > 0 else pw_g.unit_cost
                else:
                    pw_g.unit_cost = max(1, (pw_emp.staff * pw_emp.wage + pw_emp.depreciation_per_day + pw_emp.overhead_per_day) // norm_p + 4)

        # 3. Water & Propellant at Occator Refinery (Caiani 2016: normal unit cost!)
        ref = self.employers["occator-refinery"]
        if ref.status != "failed" and ref.staff > 0:
            w_g, pr_g = self.goods["water"], self.goods["propellant"]
            # With 90% closed-loop municipal water recovery (docs/research/03), Occator supplies export + net makeup (~30% of gross)
            w_eff_used = max(1, int(w_g.used_per_day * 0.30)) if self.is_v2 else w_g.used_per_day
            w_want = max(0, int(w_eff_used + (w_eff_used * w_g.target_days - w_g.stock) / 6.0))
            w_made = min(int(ref.staff * float(self.cal["productivity"]["water_tonnes_per_worker_day"]["value"])), w_want)
            if w_made > 0:
                pw_need = max(1, int(round(w_made * WATER_MELT_MWH_PER_TONNE))) if self.is_v2 else max(1, w_made // 2)
                pw_got = self._consume_good("power", pw_need)
                if pw_got > 0 and pw_emp.status != "failed":
                    if self.is_v2:
                        # 180-day rolling industrial power contract (renegotiated gradually toward market)
                        if self.day >= self.v2_power_contract_renew_day:
                            mkt = pw_g.price
                            if mkt > self.v2_power_contract_price:
                                self.v2_power_contract_price = min(mkt, self.v2_power_contract_price + max(1, (mkt - self.v2_power_contract_price) // 3))
                            elif mkt < self.v2_power_contract_price:
                                self.v2_power_contract_price = max(mkt, self.v2_power_contract_price - max(1, (self.v2_power_contract_price - mkt) // 3))
                            self.v2_power_contract_renew_day = self.day + 180
                        bill_pw_price = self.v2_power_contract_price
                    else:
                        bill_pw_price = pw_g.price
                    pb = self._transfer("occator-refinery", "ceres-power", pw_got * bill_pw_price, "industrial-power")
                    pw_emp.revenue_month += pb
                    ref.cost_month += pb
                w_actual = w_made if pw_got >= pw_need else int(w_made * (pw_got / max(1, pw_need)))
                self._produce_good("water", w_actual)
                if w_actual > 0:
                    norm_w = max(w_actual, w_g.expected_used_per_day // 2)
                    if self.is_v2:
                        # Single pass-through: strip propellant electrolysis electricity out of occator's
                        # trailing cost BEFORE pricing water so electricity is NEVER double-counted inside
                        # both water.unit_cost and propellant.unit_cost!
                        tc = self.v2_trailing_cost_day.get("occator-refinery", 0)
                        prop_mwh_w = PROPELLANT_MWH_PER_TONNE.get(self.propellant_type, 6.16)
                        pr_elec_day = int(round(pr_g.expected_used_per_day * prop_mwh_w * self.v2_power_contract_price))
                        water_tc = max(0, tc - pr_elec_day)
                        w_norm = max(w_actual, int(w_g.expected_used_per_day * 0.40))
                        w_tc = (water_tc * 75) // 100
                        w_g.unit_cost = max(11, min(16, (w_tc + w_norm // 2) // w_norm)) if w_tc > 0 else w_g.unit_cost
                    else:
                        w_g.unit_cost = max(1, (pw_got * pw_g.price + ref.staff * ref.wage * 7 // 10 + ref.depreciation_per_day + ref.overhead_per_day) // norm_w + 8)
            pr_want = max(0, int(pr_g.used_per_day + (pr_g.used_per_day * pr_g.target_days - pr_g.stock) / 6.0))
            pr_target = min(int(ref.staff * float(self.cal["productivity"]["propellant_tonnes_per_worker_day"]["value"])), pr_want)
            if pr_target > 0:
                # Keep a 2-day domestic water buffer before diverting ice water into electrolysis
                w_avail = max(0, w_g.stock - w_g.expected_used_per_day * 2) if self.is_v2 else w_g.stock
                prop_mwh = PROPELLANT_MWH_PER_TONNE.get(self.propellant_type, 6.16) if self.is_v2 else 0.5
                w_in = self._consume_good("water", min(pr_target, w_avail))
                pw_need_pr = max(1, int(round(w_in * prop_mwh))) if w_in > 0 else 0
                pw_in = self._consume_good("power", pw_need_pr) if pw_need_pr > 0 else 0
                pr_made = min(w_in, int(pw_in / prop_mwh)) if prop_mwh > 0 else w_in
                if pr_made > 0 and self.is_v2 and pw_emp.status != "failed":
                    pb_pr = self._transfer("occator-refinery", "ceres-power", pw_in * self.v2_power_contract_price, "industrial-power")
                    pw_emp.revenue_month += pb_pr
                    ref.cost_month += pb_pr
                self._produce_good("propellant", pr_made)
                if pr_made > 0:
                    if self.is_v2:
                        # Honest fuel unit cost: water + electricity (MWh/t * contract price) + electrolysis plant overhead
                        pr_g.unit_cost = max(14, w_g.unit_cost + int(round(prop_mwh * self.v2_power_contract_price)) + 2)
                    else:
                        pr_g.unit_cost = max(1, (w_in * w_g.unit_cost + pw_in * pw_g.price) // max(1, pr_made) + 8)

        # Real unit cost floor on food so local vats don't price below wages when imports briefly crest
        vats = self.employers["ceres-vats"]
        if vats.status != "failed" and vats.staff > 0:
            fg = self.goods["food"]
            f_target = min(int(vats.staff * float(self.cal["productivity"]["food_meals_per_worker_day"]["value"])), max(0, int(fg.used_per_day * 0.78 + (fg.used_per_day * fg.target_days - fg.stock) / 8.0)))
            if f_target > 0:
                pl_need = max(1, f_target // 25)
                pl_got = self._consume_good("plastics", pl_need)
                pw_got = self._consume_good("power", max(1, f_target // 8))
                eff = 1.0 if pl_got >= pl_need else max(0.55, pl_got / max(1, pl_need))
                f_made = int(f_target * eff)
                self._produce_good("food", f_made)
                if f_made > 0:
                    norm_f = max(f_made, fg.expected_used_per_day // 2)
                    if self.is_v2:
                        tc = self.v2_trailing_cost_day.get("ceres-vats", 0)
                        tot_sold = max(1, fg.expected_used_per_day)
                        fg.unit_cost = max(3, (tc + tot_sold // 2) // tot_sold) if tc > 0 else fg.unit_cost
                    else:
                        fg.unit_cost = max(5, (vats.staff * vats.wage + pl_got * self.goods["plastics"].price + pw_got * pw_g.price) // norm_f)

        # 5. Repair Yard fabricates ~30% of parts (complementing 40% Belt + 30% Europe imports).
        # Marginal cost uses actual alloy/metal ratio (0.70) + power (0.30) + direct yard labor per part.
        yard = self.employers["repair-yard"]
        if yard.status != "failed" and yard.staff > 0:
            pt_g = self.goods["parts"]
            p_want = max(1, int(pt_g.used_per_day * float(self.cal["productivity"]["parts_local_share"]["value"])))
            m_need = max(1, int(p_want * float(self.cal["productivity"]["parts_metal_per_part"]["value"])))
            pw_need = max(1, int(p_want * float(self.cal["productivity"]["parts_power_per_part"]["value"])))
            m_got = self._consume_good("metals", m_need)
            pw_got = self._consume_good("power", pw_need)
            cap_p = int(yard.staff * float(self.cal["productivity"]["parts_units_per_worker_day"]["value"]) * (0.65 + 0.35 * yard.equipment_health / 100.0))
            p_made = min(cap_p, int(m_got / 0.70) if m_got > 0 else 0)
            if p_made > 0:
                self._produce_good("parts", p_made)
                if self.is_v2:
                    # Blend local fabrication + landed import + yard operating margin (~56 scrip/unit normal cost)
                    imp_p = self.partners["belt"].export_prices.get("parts", self.goods["parts"].import_price)
                    dock_p = self.dock_import_tariff.get("parts", 3)
                    # Only ~35% of repair-yard staff fabricates/integrates parts/chips/robots;
                    # the rest does ship drydock repairs & major refits (port.py).
                    yard_ops_ps = int((yard.staff * yard.wage + yard.overhead_per_day + yard.depreciation_per_day) * 0.35) // max(1, self.goods["parts"].expected_used_per_day + self.goods["chips"].expected_used_per_day + self.goods["robots"].expected_used_per_day)
                    loc_c = (m_got * self.goods["metals"].price + pw_got * pw_g.price) // p_made + yard_ops_ps + 6
                    pt_g.unit_cost = max(1, int(0.30 * loc_c + 0.70 * (imp_p + dock_p + yard_ops_ps + 2)))
                else:
                    labor_per_part = max(4, yard.wage // 7)
                    pt_g.unit_cost = max(1, (m_got * self.goods["metals"].price + pw_got * pw_g.price) // p_made + labor_per_part)

        # 6. Firm industrial upkeep consumes American `chips` and Rest-of-Earth `robots`!
        # Scale upkeep gently by active demand, traffic & price elasticity (no draining firms during a smaller port!)
        pop_ratio = self.total_population / 1_500_000.0
        act_scale = max(0.45, min(1.15, self.port_state.traffic_scale * self.port_state.avg_traffic_share())) if self.is_v2 else 1.0
        ch_g, rb_g = self.goods["chips"], self.goods["robots"]
        ch_el = min(1.0, max(0.35, (ch_g.base_price / max(1, ch_g.price)) ** 0.5)) * (0.5 + 0.5 * act_scale)
        rb_el = min(1.0, max(0.35, (rb_g.base_price / max(1, rb_g.price)) ** 0.5)) * (0.5 + 0.5 * act_scale)
        ch_got = self._consume_good("chips", max(1, int(int(self.cal["consumption"]["chips_daily_at_15m"]["value"]) * pop_ratio * ch_el)))
        rb_got = self._consume_good("robots", max(1, int(int(self.cal["consumption"]["robots_daily_at_15m"]["value"]) * pop_ratio * rb_el)))
        ch_val = ch_got * ch_g.price
        rb_val = rb_got * rb_g.price
        if ch_val + rb_val > 0 and yard.status != "failed":
            tot = ch_val + rb_val
            payers_cr = (
                (
                    ("occator-refinery", 22), ("ceres-power", 5), ("ceres-vats", 22),
                    ("port-office", 17), ("hiring-hall", 6), ("claims-houses", 12),
                    ("clinic-spinning-ward", 6), ("ring-housing", 10),
                )
                if self.is_v2
                else (("occator-refinery", 35), ("ceres-power", 25), ("ceres-vats", 20), ("port-office", 20))
            )
            for fid, frac in payers_cr:
                pe = self.employers.get(fid)
                if pe and pe.status != "failed":
                    paid = self._transfer(fid, "repair-yard", (tot * frac) // 100, "chips-robots-upkeep")
                    pe.cost_month += paid
                    yard.revenue_month += paid

        # 7. Exports (Water Agreement with America + spot water/propellant/metals)
        if not self._is_ice_export_paused() and not self.partners["europe"].cut_off and ref.status != "failed":
            wc = self.water_contract
            if wc and wc.active and not self.partners["america"].cut_off:
                rem = max(0, wc.yearly_quota - wc.called_this_year)
                daily_call = min(rem, int(wc.yearly_quota // 365))
                if daily_call > 0:
                    sent = self._dispatch_export("america", "water", daily_call, wc.fixed_price, "occator-refinery", is_treaty=True)
                    wc.called_this_year += sent
                    wc.total_called += sent

            for pid, gid, seller in (("america", "water", "occator-refinery"),
                                     ("mars", "propellant", "occator-refinery"),
                                     ("belt", "water", "occator-refinery")):
                pt = self.partners[pid]
                if pt.cut_off:
                    continue
                g = self.goods[gid]
                if g.price > pt.import_ceilings.get(gid, g.base_price * 2):
                    pt.refusals_total += 1
                    continue
                want_q = int(pt.demand_daily.get(gid, 0) * self.belt_demand_wave * pt.credit_tightness())
                if want_q > 0:
                    self._dispatch_export(pid, gid, want_q, g.price, seller)

        # 8. Daily overhead, depreciation & REAL small-firm service revenues (fixes zombie failures!)
        for e in self.employers.values():
            if e.status == "failed" or e.is_bank:
                continue
            if e.fixed_capital > 0:
                e.fixed_capital = max(0, e.fixed_capital - e.depreciation_per_day)
            if e.overhead_per_day > 0:
                dst_oh = "port-office" if e.id != "port-office" else "ceres-council"
                paid = self._transfer(e.id, dst_oh, e.overhead_per_day, "overhead")
                e.cost_month += e.overhead_per_day
                # Record operating revenue on port-office / council (fixes invisible 3.6B/yr cash trap!)
                # loss_days is tracked once per day in _run_labor_market (avoid double-counting!)
                self.employers[dst_oh].revenue_month += paid

        # Real maintenance parts purchased & CONSUMED by major utilities/landlords (no phantom billing!)
        yd = self.employers["repair-yard"]
        if yd.status != "failed":
            pt_g = self.goods["parts"]
            for payer_id, need_base in (
                ("occator-refinery", int(self.cal["consumption"]["parts_upkeep_occator"]["value"])),
                ("ceres-power", int(self.cal["consumption"]["parts_upkeep_power"]["value"])),
                ("ring-housing", int(self.cal["consumption"]["parts_upkeep_ring_housing"]["value"])),
                ("deck-housing", int(self.cal["consumption"]["parts_upkeep_deck_housing"]["value"])),
            ):
                p_emp = self.employers[payer_id]
                if p_emp.status == "failed":
                    continue
                wear_mult = 1.35 if p_emp.equipment_health < 85 else 1.0
                want_p = max(1, int(need_base * pop_ratio * wear_mult))
                got_p = self._consume_good("parts", want_p)
                if got_p > 0:
                    paid_m = self._transfer(payer_id, "repair-yard", got_p * pt_g.price, "parts-upkeep")
                    p_emp.cost_month += paid_m
                    yd.revenue_month += paid_m
                    if p_emp.equipment_health < 100 and self.day % 7 == 0:
                        p_emp.equipment_health = min(100, p_emp.equipment_health + 2)

        # B2B service fees routed across competing open firms of the matching kind (quality/price/location)
        svc_fees = (
            ("ceres-council", "registry", int(self.cal["service_fees"]["civic-registry"]["value"]), "civic-registry"),
            ("port-office", "claims", int(self.cal["service_fees"]["claims-exchange"]["value"]), "claims-exchange"),
            ("port-office", "courier", int(self.cal["service_fees"]["amara-couriers"]["value"]), "amara-couriers"),
            ("repair-yard", "salvage", int(self.cal["service_fees"]["salvage-second-thought"]["value"]), "salvage-second-thought"),
            ("occator-refinery", "shipping", int(self.cal["service_fees"]["shipping-lines"]["value"]), "shipping-lines"),
        )
        for src_id, kind, fee, fallback_id in svc_fees:
            src_emp = self.employers[src_id]
            if src_emp.status == "failed":
                continue
            self._route_local_spending(src_id, PLACE_RING.get(src_emp.place, "company-decks"), fee, kind, "service-fee", fallback_id=fallback_id)

        if self.is_v2:
            self._run_v2_trade_and_b2b_contracts(pop_ratio)

    def _run_v2_trade_and_b2b_contracts(self, pop_ratio: float) -> None:
        # 1. Traffic-derived ship calls, fuel/water exports & bottom-up port services (port.py)
        self._run_v2_port_traffic_day()

        # 2. Housing buildout / seal contracts paid to ring-builders
        sc_cfg = self.cal["sector_contracts"]
        rb = self.employers.get("ring-builders")
        if rb and rb.status != "failed":
            h_con = int(self.expected_population * float(sc_cfg["construction_housing_daily_per_res"]["value"]))
            for ll_id, pct in (("ring-housing", 65), ("deck-housing", 35)):
                ll = self.employers[ll_id]
                if ll.status != "failed":
                    paid = self._transfer(ll_id, rb.id, (h_con * pct) // 100, "sector-contract")
                    ll.cost_month += paid
                    rb.revenue_month += paid

        # 3. Real port shore power, drydock welding/CNC, dock cranes & common habitat lifts/HVAC
        if pw_emp := self.employers.get("ceres-power"):
            if pw_emp.status != "failed":
                pw_g = self.goods["power"]
                for pfid, base_u in (("repair-yard", 13_000), ("port-office", 9_000), ("hiring-hall", 5_000), ("ring-housing", 6_000), ("deck-housing", 3_000)):
                    pe = self.employers.get(pfid)
                    if not pe or pe.status == "failed":
                        continue
                    got_pw = self._consume_good("power", max(1, int(base_u * pop_ratio)))
                    if got_pw > 0:
                        paid_pw = self._transfer(pfid, "ceres-power", got_pw * pw_g.price, "industrial-power")
                        pe.cost_month += paid_pw
                        pw_emp.revenue_month += paid_pw

        # 4. B2B contracts bought by operating firms (scaled to port-economy workforce & cash flow)
        b2b_payers = (
            ("occator-refinery", 8), ("ceres-power", 2), ("ceres-vats", 14),
            ("repair-yard", 18), ("port-office", 6), ("hiring-hall", 4),
            ("claims-houses", 10), ("clinic-spinning-ward", 3), ("ring-housing", 10),
            ("deck-housing", 9), ("retail-guild", 8), ("commons-guild", 4),
            ("ring-builders", 2), ("ceres-comms", 1), ("ceres-academy", 1),
        )
        for key, payee_id in (
            ("construction_firms_daily", "ring-builders"),
            ("manufacturing_firms_daily", "belt-works"),
            ("transit_firms_daily", "ring-transit"),
            ("comms_firms_daily", "ceres-comms"),
            ("finance_firms_daily", "claims-houses"),
        ):
            payee = self.employers.get(payee_id)
            if not payee or payee.status == "failed":
                continue
            tot = int(float(sc_cfg[key]["value"]) * pop_ratio)
            for pfid, pct in b2b_payers:
                pe = self.employers[pfid]
                if pe.status != "failed":
                    paid = self._transfer(pfid, payee_id, (tot * pct) // 100, "sector-contract")
                    pe.cost_month += paid
                    payee.revenue_month += paid

        # 4. Repair-yard subcontracts small local hull/seal benches so no venture kind lacks buyers
        yd = self.employers.get("repair-yard")
        if yd and yd.status != "failed":
            sub_budget = int(35_000 * pop_ratio)
            if any(e.founded_day > 0 and e.status != "failed" and e.kind == "yard" for e in self.employers.values()):
                paid_sub = self._route_local_spending("repair-yard", "company-decks", sub_budget, "yard", "subcontract-yard")
                yd.cost_month += paid_sub

    def _run_council_and_air(self) -> None:
        council = self.employers["ceres-council"]
        air = self.employers["ishaan-air-plant"]
        parts_need = max(1, int(int(self.cal["consumption"]["air_parts_per_500_day"]["value"]) * self.scale))
        pw_need = max(1, int(int(self.cal["consumption"]["air_power_per_500_day"]["value"]) * self.scale))
        parts_got = self._consume_good("parts", parts_need) if air.status != "failed" else 0
        pw_got = self._consume_good("power", pw_need) if air.status != "failed" else 0
        service = (
            min(1.0, air.staff / max(1, air.target_staff)) * 0.45
            + min(1.0, parts_got / max(1, parts_need)) * 0.35
            + min(1.0, pw_got / max(1, pw_need)) * 0.20
        )
        if service >= 0.85 and air.status != "failed":
            self.air_health = min(100.0, self.air_health + 0.5)
        else:
            self.air_health = max(20.0, self.air_health - (0.9 - service) * 2.5)
        # Council pays REAL suppliers (no idle pile at air plant & starving repair-yard/power!):
        #   - in v2: published per-resident life-support tariff (NO payroll-cost funding!)
        #   - in v1: legacy air_pay = payroll + overhead (kept strictly for ea4aaec bit-identity)
        #   - repair-yard receives real `parts` invoice
        #   - ceres-power receives real `power` invoice
        if self.is_v2:
            air_pay = int(round(self.expected_population * float(self.cal["macro"]["air_tariff_per_resident_day"]["value"])))
            if air_pay > 0 and air.status != "failed":
                got_a = self._transfer("ceres-council", "ishaan-air-plant", min(council.cash, air_pay), "council-air-tariff")
                air.revenue_month += got_a
                council.cost_month += got_a
        else:
            air_pay = air.staff * air.wage + air.overhead_per_day
            if air_pay > 0:
                got_a = self._transfer("ceres-council", "ishaan-air-plant", min(council.cash, air_pay), "council-air-budget")
                air.revenue_month += got_a
                council.cost_month += got_a
        parts_bill = parts_got * self.goods["parts"].price
        if parts_bill > 0 and self.employers["repair-yard"].status != "failed":
            got_p = self._transfer("ceres-council", "repair-yard", min(council.cash, parts_bill), "council-air-parts")
            self.employers["repair-yard"].revenue_month += got_p
            council.cost_month += got_p
        pw_bill = pw_got * self.goods["power"].price
        if pw_bill > 0 and self.employers["ceres-power"].status != "failed":
            got_pw = self._transfer("ceres-council", "ceres-power", min(council.cash, pw_bill), "council-air-power")
            self.employers["ceres-power"].revenue_month += got_pw
            council.cost_month += got_pw
        if self.is_v2:
            sc_cfg = self.cal["sector_contracts"]
            for key, payee_id in (
                ("education_council_daily_per_res", "ceres-academy"),
                ("culture_council_daily_per_res", "commons-guild"),
                ("comms_council_daily_per_res", "ceres-comms"),
                ("construction_council_daily_per_res", "ring-builders"),
            ):
                payee = self.employers.get(payee_id)
                if payee and payee.status != "failed":
                    mult_c = self.council_contract_mult if self.is_v2 else 1.0
                    amt = int(self.expected_population * float(sc_cfg[key]["value"]) * mult_c)
                    got_c = self._transfer("ceres-council", payee_id, min(council.cash, amt), "council-contract")
                    payee.revenue_month += got_c
                    council.cost_month += got_c
        # Real response when air falls: Council raises emergency Air Right levy, borrows if broke,
        # buys parts at a premium, and air-plant raises wages to attract repair crews!
        if self.air_health < 88.0 and self.emergency_levy == 0:
            self.emergency_levy = 2
            self.tax_rate_income_bps = self.base_tax_rate_income_bps + 200
            self._emit("air", "ishaan-air-plant", [], ["ceres-council", "ishaan-air-plant"], f"Council enacted a 2% Air Right levy (air {self.air_health:.0f}%).")
        elif self.air_health >= 96.0 and self.emergency_levy > 0:
            self.emergency_levy = 0
            self.tax_rate_income_bps = self.base_tax_rate_income_bps
        if self.air_health < 85.0:
            # Emergency working-capital bridge from Credit Union if Council is broke
            if council.cash < air_pay + parts_bill:
                bc = self.banks["ceres-credit"]
                if bc.status != "receivership":
                    self._issue_loan(bc.id, council.id, max(5_000_000, air_pay + parts_bill))
            # Air plant hires aggressively & pays premium when air drops
            if air.status != "failed" and air.staff < air.target_staff:
                air.wage = min(84, air.wage + 1)

    # ------------------------------------------------------------------
    # Cohort & Individual Daily Consumption / Wages
    # ------------------------------------------------------------------
    def _run_cohorts_day(self, dow: int) -> None:
        fp = self.goods["food"].price
        pwb = max(1, self.goods["power"].price if self.is_v2 else self.goods["power"].price // 2)
        wtb = max(1, self.goods["water"].price // 4)
        tax_bps = self.tax_rate_income_bps
        if self.is_v2:
            self._run_v2_cohorts_day(dow, fp, pwb, wtb, tax_bps)
            return

        work_day = dow < 6
        for c in self.cohorts.values():
            n = c.count
            if n <= 0:
                continue
            eid = TRADE_TO_EMPLOYER.get(c.trade)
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

            ll = "deck-housing" if c.ring == "company-decks" else "ring-housing"
            if self.employers[ll].status != "failed":
                paid_r = self._transfer(c.account_id, ll, n * c.rent_per_day, "rent")
                self.employers[ll].revenue_today += paid_r
                self.employers[ll].revenue_month += paid_r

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

    def _run_v2_cohorts_day(self, dow: int, fp: int, pwb: int, wtb: int, tax_bps: int) -> None:
        work_day = dow < 6
        dep_by_ring: dict[str, list[Cohort]] = {}
        emp_by_ring: dict[str, list[Cohort]] = {}
        for c in self.cohorts.values():
            if c.count <= 0:
                continue
            if c.trade == "dependent" and not c.shareholder:
                dep_by_ring.setdefault(c.ring, []).append(c)
            elif c.employed > 0 and not c.shareholder:
                emp_by_ring.setdefault(c.ring, []).append(c)
            if work_day and c.employed > 0:
                eid = TRADE_TO_EMPLOYER.get(c.trade)
                if eid and eid in self.employers:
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

        # O(W + D) household support: working adults fund dependents in the same ring via bank clearing
        sc_cfg = self.cal["sector_contracts"]
        ord_dep_d = (
            (float(sc_cfg["retail_hh_daily_per_res"]["value"])
             + float(sc_cfg["manufacturing_hh_daily_per_res"]["value"])
             + float(sc_cfg["culture_hh_daily_per_res"]["value"])
             + float(sc_cfg["finance_hh_daily_per_res"]["value"])) * 0.55
            + float(sc_cfg["transit_hh_daily_per_res"]["value"])
            + float(sc_cfg["comms_hh_daily_per_res"]["value"])
            + float(sc_cfg["education_hh_daily_per_res"]["value"])
            + float(sc_cfg["clinic_visit_hh_daily_per_res"]["value"])
        )
        for ring, dlist in dep_by_ring.items():
            wlist = emp_by_ring.get(ring, [])
            if not wlist:
                continue
            tot_emp = sum(w.employed for w in wlist)
            tot_dep = sum(d.count for d in dlist)
            if tot_emp <= 0 or tot_dep <= 0:
                continue
            ring_dep_need = sum(
                int(d.count * (2 * fp + d.rent_per_day + (pwb + wtb) / 3.0 + ord_dep_d + 0.5))
                for d in dlist
            )
            if ring_dep_need <= 0:
                continue
            # Collect exact whole scrip from working cohorts into ring pool (preserving exact bank.deposits & ext_reserves)
            pool_tot = 0
            for w in wlist:
                want = (ring_dep_need * w.employed) // tot_emp
                if want <= 0:
                    continue
                if w.money < want and w.deposit > 0:
                    pull = min(w.deposit, want - w.money)
                    w.deposit -= pull
                    w.money += pull
                take = min(want, max(0, w.money))
                if take > 0:
                    wb = self.banks[w.bank_id]
                    w.money -= take
                    wb.deposits -= take
                    wb.ext_reserves -= take
                    pool_tot += take
            if pool_tot > 0:
                rem = pool_tot
                for idx, d in enumerate(dlist):
                    part = rem if idx == len(dlist) - 1 else (pool_tot * d.count) // tot_dep
                    if part > 0:
                        db = self.banks[d.bank_id]
                        d.money += part
                        db.deposits += part
                        db.ext_reserves += part
                        rem -= part
                self.ledger_by_reason["household-support"] = self.ledger_by_reason.get("household-support", 0) + pool_tot

        hh_ord_items = (
            ("retail-guild", float(sc_cfg["retail_hh_daily_per_res"]["value"]), True),
            ("belt-works", float(sc_cfg["manufacturing_hh_daily_per_res"]["value"]), True),
            ("ring-transit", float(sc_cfg["transit_hh_daily_per_res"]["value"]), False),
            ("ceres-comms", float(sc_cfg["comms_hh_daily_per_res"]["value"]), False),
            ("commons-guild", float(sc_cfg["culture_hh_daily_per_res"]["value"]), True),
            ("ceres-academy", float(sc_cfg["education_hh_daily_per_res"]["value"]), False),
            ("claims-houses", float(sc_cfg["finance_hh_daily_per_res"]["value"]), True),
            ("clinic-spinning-ward", float(sc_cfg["clinic_visit_hh_daily_per_res"]["value"]), False),
        )
        # Stagger ordinary-trade billing across 7 days (exact 7x batch per cohort -> 7x faster, identical weekly flow!)
        slot = self.day % 7
        for idx, c in enumerate(self.cohorts.values()):
            n = c.count
            if n <= 0:
                continue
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
                self.v2_cons_month += rev

            ll = "deck-housing" if c.ring == "company-decks" else "ring-housing"
            if self.employers[ll].status != "failed":
                paid_r = self._transfer(c.account_id, ll, n * c.rent_per_day, "rent")
                self.employers[ll].revenue_today += paid_r
                self.employers[ll].revenue_month += paid_r
                self.v2_cons_month += paid_r

            u_n = n // 3
            pw_n = max(1, int(round(n * float(self.cal["consumption"]["power_units_per_person_day"]["value"])))) if self.is_v2 else u_n
            if pw_n > 0:
                pw_got = self._consume_good("power", min(pw_n, c.money // pwb))
                if pw_got > 0:
                    pr = self._transfer(c.account_id, "ceres-power", pw_got * pwb, "power-bill")
                    self.employers["ceres-power"].revenue_today += pr
                    self.employers["ceres-power"].revenue_month += pr
                    self.v2_cons_month += pr
            if u_n > 0:
                wt_got = self._consume_good("water", min(u_n, c.money // wtb))
                if wt_got > 0:
                    wr = self._transfer(c.account_id, "occator-refinery", wt_got * wtb, "water-buy")
                    self.employers["occator-refinery"].revenue_today += wr
                    self.employers["occator-refinery"].revenue_month += wr
                    self.v2_cons_month += wr
                    # 90% of domestic water is recycled back through closed-loop ECLSS
                    self._produce_good("water", (wt_got * 9) // 10)

            if (idx % 7 == slot) and c.trade != "unemployed":
                pc_now = (c.money + c.deposit) // n
                if c.shareholder:
                    mult_disc, mult_ess = 3.0, 1.0
                elif c.trade == "dependent":
                    mult_disc, mult_ess = (0.35 if pc_now < 350 else 0.55), (0.80 if pc_now < 200 else 1.0)
                else:
                    # Workers pull back optional spending as savings shrink to rebuild a cushion
                    mult_disc = 0.35 if pc_now < 350 else (0.70 if pc_now < 900 else 1.0)
                    mult_ess = 0.75 if pc_now < 200 else 1.0
                want_tot = 0
                for _oid, rate, is_disc in hh_ord_items:
                    want_tot += int(n * rate * 7.0 * (mult_disc if is_disc else mult_ess))
                if c.money < want_tot and c.deposit > 0:
                    pull = min(c.deposit, want_tot - c.money)
                    c.deposit -= pull
                    c.money += pull
                for oid, rate, is_disc in hh_ord_items:
                    emp_o = self.employers.get(oid)
                    if emp_o and emp_o.status != "failed":
                        amt = int(n * rate * 7.0 * (mult_disc if is_disc else mult_ess))
                        if amt > 0:
                            paid_o = self._transfer(c.account_id, oid, amt, "hh-service")
                            emp_o.revenue_month += paid_o
                            self.v2_cons_month += paid_o

    def _run_residents_day(self, dow: int) -> None:
        fp = self.goods["food"].price
        pwb = max(1, self.goods["power"].price if self.is_v2 else self.goods["power"].price // 2)
        wtb = max(1, self.goods["water"].price // 4)
        tax_bps = self.tax_rate_income_bps
        do_util, do_wk = (self.day % 3 == 0), (self.day % 7 == 0)
        slot = self.day % 7
        owned_open = {e.owner_id for e in self.employers.values() if e.owner_id and e.status != "failed"}
        air_pen = (82.0 - self.air_health) * 0.0009 if self.air_health < 82.0 else 0.0
        # Pre-index highest-skilled coworker per employer once per day (O(N), zero O(N^2))
        mentor_by_emp: dict[str, tuple[str, str, int]] = {}
        open_emps_sorted: list[Employer] = []
        if self.is_v2:
            for q in self.people.values():
                if q.employer and q.doing != "away" and q.sick_days == 0:
                    e_q = self.employers.get(q.employer)
                    if e_q and e_q.skill_id:
                        lv = q.skills.get(e_q.skill_id, 0)
                        prev = mentor_by_emp.get(q.employer)
                        if prev is None or lv > prev[2]:
                            mentor_by_emp[q.employer] = (q.id, q.name, lv)
            open_emps_sorted = sorted(
                (e for e in self.employers.values()
                 if e.status == "open" and not e.is_bank and not e.hours_cut and e.staff < e.target_staff
                 and e.cash > max(e.wage * 14, e.staff * e.wage * 10)),
                key=lambda x: x.wage, reverse=True,
            )

        for idx, p in enumerate(self.people.values()):
            p.fed_today = 0
            if p.sick_days > 0:
                p.sick_days -= 1
                paid = self._transfer(p.id, "clinic-spinning-ward", 25, "clinic-fee") if self.employers["clinic-spinning-ward"].status != "failed" else 0
                self.employers["clinic-spinning-ward"].revenue_month += paid
                p.health = min(100, p.health + (12 if paid > 0 else 5))
            elif p.doing != "away" and self.rng.random() < (0.0018 + air_pen + (0.015 if p.missed_meals >= 2 else 0.0)):
                p.sick_days = self.rng.randint(2, 4)
                p.health = max(20, p.health - 22)
                self.illness_month += 1
                self._note_choice(p, f"Fell ill (air {self.air_health:.0f}%) and took {p.sick_days} days off.")

            # Learning alongside work: slow apprenticeship (35-56d) grants modest skill + separate certificate
            if p.training_days_left > 0:
                p.training_days_left -= 1
                if p.training_days_left == 0 and p.training_skill:
                    sid = p.training_skill
                    sname = self.content.skills[sid].name if sid in self.content.skills else sid
                    if self.is_v2:
                        self._gain_skill(p, sid, self.rng.randint(28, 42), source="apprenticeship")
                        lvl = p.skills.get(sid, 0)
                        cert = f"{sid}:journeyman" if (lvl >= 450 and f"{sid}:apprentice" in p.certs) else f"{sid}:apprentice"
                        if cert not in p.certs:
                            p.certs.append(cert)
                            tier = "journeyman" if cert.endswith("journeyman") else "apprentice"
                            self._note_choice(p, f"Earned {tier} certificate in {sname} (skill {lvl}).", tag="cert")
                        else:
                            self._note_choice(p, f"Completed evening study in {sname} (skill {lvl}).", tag="cert")
                    else:
                        p.skills[sid] = min(1000, p.skills.get(sid, 0) + 180)
                        self._note_choice(p, f"Finished apprenticeship in {sname}.")
                    p.training_skill = None

            mi = False
            # In v2, apprenticeships run alongside work and do NOT cut off pay!
            can_work = (p.training_days_left == 0) if not self.is_v2 else True
            if p.employer and p.doing != "away" and p.sick_days == 0 and can_work:
                e = self.employers[p.employer]
                if e.status != "failed" and (p.routine.days_mask & (1 << dow)):
                    paid = self._transfer(e.id, p.id, int(p.wage * (0.75 if e.hours_cut else 1.0)), "payroll")
                    if paid > 0:
                        e.payroll_today += paid
                        e.cost_month += paid
                        tax = (paid * tax_bps) // 10000
                        if tax > 0:
                            self._transfer(p.id, "ceres-council", tax, "income-tax")
                        mi = e.includes_meal
                        # Weekly on-the-job skill gain (most skill comes from working, helped by a mentor!)
                        if self.is_v2 and (idx % 7 == slot) and e.skill_id:
                            m_info = mentor_by_emp.get(e.id)
                            cur_lv = p.skills.get(e.skill_id, 0)
                            has_mentor = m_info is not None and m_info[0] != p.id and m_info[2] >= cur_lv + 60
                            base_xp = 5 if has_mentor else 3
                            self._gain_skill(p, e.skill_id, base_xp, mentor_name=m_info[1] if has_mentor else None, source=f"work at {e.name}")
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
                rent = self.rent_by_place.get(p.home, 0)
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

            if (idx % 7 == slot) and p.doing != "away":
                self._pursue_ambition(p, owned_open)
                if self.is_v2:
                    self._run_person_life_turns(p, owned_open, open_emps_sorted)
                # Rich individual owners (not only cohorts!) spend surplus wealth into Ceres & imports
                if self.is_v2 and (p.money + p.deposit) > 15_000:
                    if p.money < 6_000 and p.deposit > 10_000:
                        pull = min(p.deposit - 5_000, (p.money + p.deposit) // 12)
                        p.deposit -= pull
                        p.money += pull
                    spend = max(0, (p.money - 6_000) // 10)
                    if spend >= 100:
                        pring = PLACE_RING.get(p.home, "inner")
                        for dst_id, frac, rsn in (
                            ("ring-housing", 26, "housing-upgrade"),
                            ("clinic-spinning-ward", 22, "private-clinic"),
                            ("retail-guild", 16, "luxury-retail"),
                            ("ceres-vats", 12, "luxury-food"),
                            ("belt-works", 8, "luxury-goods"),
                        ):
                            de = self.employers.get(dst_id)
                            if de and de.status != "failed":
                                got = self._transfer(p.id, dst_id, (spend * frac) // 100, rsn)
                                de.revenue_month += got
                                self.v2_cons_month += got
                        self._route_local_spending(p.id, pring, (spend * 6) // 100, "food", "luxury-local", fallback_id="wanjiru-counter")
                        self._route_local_spending(p.id, pring, (spend * 5) // 100, "bots", "bot-purchase", fallback_id="emeka-bots")
                        if not self.partners["america"].cut_off and not self.partners["europe"].cut_off:
                            self._transfer(p.id, "america", (spend * 5) // 100, "american-luxury")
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
                nr = self.rent_by_place[nh]
                if p.wage >= nr + 14 and (p.money + p.deposit) >= nr * 50:
                    p.home, p.routine.home_place = nh, nh
                    self._note_choice(p, f"Upgraded housing to {self.places[nh].name}.")
                    return
        if p.id not in owned_open and p.ambition == "learn-trade" and p.training_days_left == 0 and p.sick_days == 0:
            if self.is_v2:
                sid, why = self._pick_training_skill(p)
                if sid and sid in self.content.skills:
                    sdef = self.content.skills[sid]
                    need_cert = (f"{sid}:apprentice" not in p.certs) or (p.skills.get(sid, 0) >= 450 and f"{sid}:journeyman" not in p.certs)
                    if need_cert and p.money >= sdef.apprentice_fee + 260 and self.rng.random() < 0.08:
                        me = SKILL_EMPLOYER.get(sid, "hiring-hall")
                        if self._transfer(p.id, me, sdef.apprentice_fee, "training-fee") == sdef.apprentice_fee:
                            dur = self.rng.randint(35, 56)
                            p.training_skill, p.training_days_left = sid, dur
                            self._note_choice(p, f"Enrolled in {dur}-day evening {sdef.name} study ({sdef.apprentice_fee} scrip) for {why}.")
                            return
            else:
                for sid, sdef in self.content.skills.items():
                    if p.skills.get(sid, 0) < 320 and p.money >= sdef.apprentice_fee + 260:
                        me = SKILL_EMPLOYER.get(sid, "hiring-hall")
                        if self._transfer(p.id, me, sdef.apprentice_fee, "training-fee") == sdef.apprentice_fee:
                            p.training_skill, p.training_days_left = sid, 7
                            self._note_choice(p, f"Paid {sdef.apprentice_fee} scrip to apprentice in {sdef.name}.")
                            return

    def _run_person_life_turns(self, p: Person, owned_open: set[str], open_emps: list[Employer]) -> None:
        """Real state-changing weekly life turns: raises, quits, borrowing, ties, partnerships, dependents."""
        # 1. Voluntary quit or move to higher-paying open post (named residents live by the same rules!)
        if p.employer and p.id not in owned_open and p.sick_days == 0 and p.doing != "away":
            cur_e = self.employers.get(p.employer)
            if cur_e and cur_e.status != "failed" and not cur_e.is_bank:
                # Quit strained/hours-cut job if savings can cushion a search or better opening exists
                if cur_e.hours_cut and p.money + p.deposit > 450 and self.rng.random() < 0.025:
                    cur_e.staff = max(0, cur_e.staff - 1)
                    old_name = cur_e.name
                    p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = None, 0, None, True, None
                    self.quits_total += 1
                    self._note_choice(p, f"Quit {old_name} after cut shifts and reduced pay.")
                    return
                # Switch to meaningfully better-paying open job (skill match or >= +8 scrip/shift)
                if open_emps and self.rng.random() < 0.008:
                    cand = open_emps[0]
                    if cand.id != cur_e.id and cand.wage >= p.wage + 8 and cand.staff < cand.target_staff:
                        old_name, old_w = cur_e.name, p.wage
                        cur_e.staff = max(0, cur_e.staff - 1)
                        p.employer, p.wage, p.job_title, p.routine.work_place = cand.id, cand.wage, f"{cand.name} staff", cand.place
                        cand.staff += 1
                        self.quits_total += 1
                        self.hires_month += 1
                        self._note_choice(p, f"Left {old_name} ({old_w}/shift) for {cand.name} ({cand.wage}/shift).")
                        return
                # Merit/tenure raise when skilled & employer has cash headroom
                skill_lv = p.skills.get(cur_e.skill_id, 0) if cur_e.skill_id else 0
                if cur_e.status == "open" and not cur_e.hours_cut and skill_lv >= 450 and p.wage < int(cur_e.base_wage * 1.35) and cur_e.cash > cur_e.staff * cur_e.wage * 20 and self.rng.random() < 0.006:
                    old_w = p.wage
                    p.wage += max(2, min(6, (cur_e.base_wage // 12)))
                    self._note_choice(p, f"Promoted with a raise at {cur_e.name} ({old_w} -> {p.wage} scrip/shift, skill {skill_lv}).")
                    return

        # 1b. Stated ambitions act (berth deposit or staying for ties, buying a bot, extra debt payoff)
        wealth_now = p.money + p.deposit
        if wealth_now > p.goal_peak_savings:
            p.goal_peak_savings = wealth_now
            p.goal_missed_logged = False
        if p.ambition == "save-for-berth":
            if wealth_now >= 2400:
                anchor = next(((t, self.people.get(str(t[0]))) for t in p.ties if str(t[1]) in (_FAMILY_TIE_KINDS | _PATRON_TIE_KINDS) and int(t[2]) >= 25 and self.people.get(str(t[0])) is not None), None)
                if anchor and self.rng.random() < 0.55:
                    t, anc_p = anchor
                    p.ambition = "move-up-ring"
                    self._note_choice(p, f"Saved {wealth_now:,} scrip for a berth, but stayed on Ceres for {anc_p.name} ({t[1]}).")
                    return
                if p.money < 600 and p.deposit >= 600:
                    p.deposit -= 600
                    p.money += 600
                po = self.employers.get("port-office")
                if po and po.status != "failed" and self._transfer(p.id, "port-office", 600, "berth-deposit") == 600:
                    po.revenue_month += 600
                    p.ambition = "steady-living"
                    self._note_choice(p, f"Paid a 600-scrip berth deposit at Port Office (savings {wealth_now:,}).")
                    return
            elif p.goal_peak_savings >= 600 and wealth_now < p.goal_peak_savings // 2 and not p.goal_missed_logged:
                p.goal_missed_logged = True
                self._note_choice(p, f"Fell back on berth savings ({wealth_now:,} vs {p.goal_peak_savings:,} peak).")
                return
        elif p.ambition == "buy-bot" and not p.owns_bot and wealth_now >= 1200:
            if p.money < 900 and p.deposit >= 900:
                p.deposit -= 900
                p.money += 900
            if p.money >= 900:
                pring = PLACE_RING.get(p.home, "inner")
                paid_b = self._route_local_spending(p.id, pring, 900, "bots", "bot-purchase", fallback_id="emeka-bots")
                if paid_b >= 450:
                    p.owns_bot = True
                    p.ambition = "steady-living"
                    self._note_choice(p, f"Bought a helper bot for {paid_b} scrip.")
                    return
        elif p.ambition == "pay-off-debt" and p.debt > 0 and wealth_now >= 400 and self.rng.random() < 0.25:
            bank = self.banks.get(p.bank_id)
            if bank and bank.status != "receivership":
                paid_d = self._repay_loan_principal(p.id, bank.id, min(p.debt, 200), allow_savings=True)
                if paid_d > 0:
                    if p.debt == 0:
                        p.ambition = "save-for-berth"
                        p.credit_score = min(100, p.credit_score + 5)
                        self._note_choice(p, f"Cleared final {paid_d} scrip debt to {bank.name}.")
                    else:
                        self._note_choice(p, f"Paid down {paid_d} scrip extra toward {bank.name} debt ({p.debt} left).")
                    return

        # 2. Emergency individual borrowing from named bank when cash & savings run dry
        if p.debt < 2400 and (p.money + p.deposit) < 120 and p.credit_score >= 45 and p.missed_debt_months == 0 and self.rng.random() < 0.08:
            bank = self.banks.get(p.bank_id)
            if bank and bank.status != "receivership" and bank.credit_multiplier() > 0.0:
                amt = 320 if p.employer else 180
                if self._issue_loan(bank.id, p.id, amt) == amt:
                    self._note_choice(p, f"Borrowed {amt} scrip from {bank.name} while short of cash ({p.money} on hand).")
                    return

        # 3. Tie pressures (family support, patron vouch/favour, creditor repayment, peer help, rivalry, partnerships)
        if p.ties and self.rng.random() < 0.14:
            ti = self.rng.randrange(len(p.ties))
            tie = p.ties[ti]
            tid, kind, trust = str(tie[0]), str(tie[1]), int(tie[2])
            other = self.people.get(tid)
            if other and other.doing != "away":
                # Patron vouches an unemployed resident into an open job at patron's employer
                if kind in _PATRON_TIE_KINDS and not p.employer and p.seeking and other.employer in self.employers:
                    pe = self.employers[other.employer]
                    if pe.status == "open" and not pe.is_bank and pe.staff < pe.target_staff and trust >= 15:
                        p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = pe.id, pe.wage, f"{pe.name} staff", False, pe.place
                        pe.staff += 1
                        self.hires_month += 1
                        tie[2] = min(100, trust + 6)
                        self._note_choice(p, f"Hired at {pe.name} ({pe.wage}/shift) after {other.name} ({kind}) vouched.")
                        return
                # Family help when kin is short of cash
                if kind in _FAMILY_TIE_KINDS and other.money < 220 and p.money > 480:
                    amt = min(160, (p.money - 320) // 2)
                    if amt >= 30 and self._transfer(p.id, other.id, amt, "family-help") == amt:
                        tie[2] = min(100, trust + 4)
                        self._note_choice(p, f"Sent {amt} scrip to {other.name} ({kind}) who was down to {other.money - amt} scrip.")
                        self._note_choice(other, f"Received {amt} scrip help from {p.name} while short of cash.")
                        return
                # Unable to help family in need -> real trust friction
                if kind in _FAMILY_TIE_KINDS and other.money < 120 and p.money < 180 and trust > -20 and self.rng.random() < 0.25:
                    tie[2] = trust - 6
                    self._note_choice(p, f"Could not help {other.name} ({kind}) with rent money; trust fell to {tie[2]}.")
                    return
                # Patron/creditor calls in a small owed favour or payment
                if kind in (_PATRON_TIE_KINDS | _DEBT_TIE_KINDS) and trust >= 0 and other.money < 550 and p.money > 360 and self.rng.random() < 0.30:
                    amt = min(90, (p.money - 260) // 3)
                    if amt >= 25 and self._transfer(p.id, other.id, amt, "tie-favor") == amt:
                        tie[2] = min(100, trust + 4)
                        self._note_choice(p, f"Returned a {amt}-scrip favour to {other.name} ({kind}).")
                        self._note_choice(other, f"Collected {amt} scrip on a favour owed by {p.name}.")
                        return
                # Creditor friction when short of cash -> falling out
                if kind in _DEBT_TIE_KINDS and p.money < 160 and self.rng.random() < 0.25:
                    tie[2] = max(-50, trust - 8)
                    if tie[2] <= -10:
                        self._note_choice(p, f"Fell out with {other.name} ({kind}) over unpaid favours (trust {tie[2]}).")
                    else:
                        self._note_choice(p, f"Put off {other.name} ({kind}) while short on cash (trust {tie[2]}).")
                    return
                # Neighbor / colleague small peer loan / help
                if kind in ("neighbor", "colleague", "crewmate", "regular", "acquaintance") and other.money < 180 and p.money > 420 and trust >= 20 and self.rng.random() < 0.25:
                    amt = min(60, (p.money - 340) // 2)
                    if amt >= 20 and self._transfer(p.id, other.id, amt, "neighbor-help") == amt:
                        tie[2] = min(100, trust + 5)
                        self._note_choice(p, f"Lent {amt} scrip to {other.name} ({kind}).")
                        self._note_choice(other, f"Borrowed {amt} scrip from {p.name} ({kind}).")
                        return
                # Rival / former-crew clash at same employer or dock
                if kind in ("rival", "former-crew", "former-captain") and self.rng.random() < 0.20:
                    tie[2] = max(-60, trust - 6)
                    self._note_choice(p, f"Clashed with {other.name} ({kind}) over standing (trust {tie[2]}).")
                    return
                # Partnership formed with trusted neighbor/colleague (real tie mutation!)
                if kind in ("neighbor", "colleague") and trust >= 50 and p.age >= 20 and all(t[1] != "partner" for t in p.ties) and self.rng.random() < 0.15:
                    tie[1] = "partner"
                    tie[2] = min(100, trust + 10)
                    self._note_choice(p, f"Formed a partnership with {other.name}.")
                    return
                # Partnership ended if trust collapses
                if kind == "partner" and trust <= -10:
                    p.ties.pop(ti)
                    self._note_choice(p, f"Ended partnership with {other.name} (trust {trust}).")
                    return
                # Rare child/dependent added for partnered working-age adults (max 3)
                if kind == "partner" and 22 <= p.age <= 42 and p.dependents < 3 and (p.money + p.deposit) > 400 and self.rng.random() < 0.008:
                    p.dependents += 1
                    self._note_choice(p, f"Had a child with {other.name} (now {p.dependents} dependent(s) in household).")
                    return

    # ------------------------------------------------------------------
    # Monthly Accounting, Banking, Europe Credit Line & Share Foreclosure
    # ------------------------------------------------------------------
    def _run_monthly_accounting_and_dividends(self) -> None:
        fam_cohorts = [c for c in self.cohorts.values() if c.shareholder and c.shares > 0]
        fam_houses = [h for h in self.houses.values() if not h.exited and h.shares > 0]
        tot_sh = sum(c.shares for c in fam_cohorts) + sum(h.shares for h in fam_houses)
        ref = self.employers["occator-refinery"]

        # Water royalty: 15% of net water export margin
        roy_pool = min(max(0, ref.cash // 4), (max(0, self.water_export_margin_month) * int(self.cal["macro"]["water_royalty_pct"]["value"])) // 100)
        per_share = roy_pool // TOTAL_SHARES if roy_pool > 0 else 0
        self.last_water_royalty_per_share = per_share
        self.water_export_margin_month = 0
        if per_share > 0:
            for r in self.shares.ranges:
                amt = r.count * per_share
                payee = r.proxy if (r.proxy and r.proxy in self.employers and not self.employers[r.proxy].is_bank) else r.holder
                self._transfer(ref.id, payee, amt, "water-royalty-proxy" if r.proxy else "water-royalty")

        for e in self.employers.values():
            if e.status == "failed" or e.is_bank:
                continue
            if self.is_v2 and e.id in self.v2_trailing_cost_day and e.cost_month > 0:
                # Smooth EWMA of full daily operating + input + B2B + debt-service cost (Caiani 2016)
                prev = self.v2_trailing_cost_day[e.id]
                cur_d = (e.cost_month + e.depreciation_per_day * 30) // 30
                self.v2_trailing_cost_day[e.id] = max(1, (prev * 2 + cur_d) // 3)
            net = e.revenue_month - e.cost_month
            if self.is_v2:
                # Deduct real monthly capital depreciation before profit tax & cash dividends
                depr_mo = e.depreciation_per_day * 30
                net -= depr_mo
                # Real depreciation reserve funds replacement capital ONLY out of healthy surplus (never starves working capital!)
                payroll_mo = max(1, e.staff * e.wage * 26)
                reserve_cash = max(e.overhead_per_day * 60, payroll_mo * 2)
                if depr_mo > 0 and net >= 0 and e.cash > reserve_cash and e.kind not in ("council", "registry") and e.id != "ring-builders":
                    rep_budget = min(depr_mo // 2, (e.cash - reserve_cash) // 4)
                    if rep_budget >= 50_000 and (e.equipment_health < 94 or e.fixed_capital < max(1, e.staff * 10_000)):
                        rep_dst = "repair-yard" if e.id != "repair-yard" else "ring-builders"
                        if self.employers[rep_dst].status != "failed":
                            spent_r = self._transfer(e.id, rep_dst, rep_budget, "capex-replacement")
                            if spent_r > 0:
                                e.fixed_capital += spent_r
                                e.equipment_health = min(100, e.equipment_health + 2)
                                self.employers[rep_dst].revenue_month += spent_r
                                self.v2_inv_month += spent_r
                # Retire debt out of idle cash well above 2.5 months payroll when profitable
                if e.debt > 0 and net >= 0 and e.cash > (payroll_mo * 5) // 2 and e.kind != "council":
                    pay_d = min(e.debt, (e.cash - (payroll_mo * 5) // 2) // 4)
                    if pay_d > 0:
                        self._repay_loan_principal(e.id, e.bank_id, pay_d)
            e.profit_month = net
            e.revenue_month = e.cost_month = 0
            # Owners only draw idle cash above 4 months payroll from debt-free, non-loss-making firms
            # (stops dead cash piling up at air plant/schools/belt-works WITHOUT starving vital firms!)
            excess_cash_div = 0
            if self.is_v2 and e.kind not in ("council", "registry") and e.staff > 0 and e.debt == 0 and net >= 0:
                four_mo = e.staff * e.wage * 104 + e.overhead_per_day * 120
                if e.cash > four_mo:
                    excess_cash_div = (e.cash - four_mo) // 10
            if net <= 0 and excess_cash_div <= 0:
                continue
            if net > 0 and e.kind not in ("council", "registry", "air"):
                tax = (net * self.tax_rate_profit_bps) // 10000
                if tax > 0:
                    self._transfer(e.id, "ceres-council", tax, "corp-tax")
                    net -= tax
            # Mature cash-rich firms distribute more earnings instead of hoarding billions idle
            if e.kind in ("housing", "port"):
                payout_pct, reserve_days = 88, 12
            elif e.equipment_health >= 88 and e.cash > e.staff * e.wage * 36 and e.debt < e.fixed_capital // 2:
                payout_pct, reserve_days = 86, 18
            else:
                payout_pct, reserve_days = 68, 20
            net_div = (max(0, net) * payout_pct) // 100
            # Reserve covers actual operating expenses (not just payroll!), protecting capital-intensive
            # automated plants like occator-refinery (5k staff) and ceres-power (6k staff) from stripping cash bare.
            op_reserve = max(e.staff * e.wage * reserve_days, (e.cost_month * 3) // 2) if self.is_v2 else (e.staff * e.wage * reserve_days)
            div_pool = min(net_div + excess_cash_div, max(0, e.cash - op_reserve))
            if div_pool <= 0:
                continue
            for ok, pct in self.owners.get(e.id, {}).items():
                amt = (div_pool * pct) // 100
                if amt <= 0:
                    continue
                if ok == "america":
                    if not self.partners["america"].cut_off and not self.partners["europe"].cut_off:
                        self._transfer(e.id, "america", amt, "america-dividend")
                elif ok == "families" and tot_sh > 0:
                    for c in fam_cohorts:
                        part = (amt * c.shares) // tot_sh
                        if part > 0:
                            self._transfer(e.id, c.account_id, part, "family-dividend")
                    for h in fam_houses:
                        part = (amt * h.shares) // tot_sh
                        if part > 0:
                            self._transfer(e.id, h.account_id, part, "family-dividend")
                elif ok.startswith("person:") and ok[7:] in self.people:
                    # No artificial 2,500 owner-draw cap (was trapping 347M at wanjiru-counter & 217M at emeka-bots!)
                    paid = self._transfer(e.id, ok[7:], amt, "owner-draw")
                    if paid > 0:
                        self._note_choice(self.people[ok[7:]], f"Drew {paid:,} scrip profit from {e.name}.", tag="owner-draw")
                elif ok in self.employers and ok != e.id:
                    self._transfer(e.id, ok, amt, "council-dividend")
            reinv = (net * (8 if e.kind in ("housing", "port") else 18)) // 100
            reinv_floor = max(e.staff * e.wage * 28, (e.cost_month * 3) // 2) if self.is_v2 else (e.staff * e.wage * 28)
            if reinv > 0 and e.cash > reinv_floor and self.employers["repair-yard"].status != "failed":
                spent = self._transfer(e.id, "repair-yard", min(reinv, e.cash // 8), "capex-local")
                if spent > 0:
                    e.fixed_capital += spent
                    e.equipment_health = min(100, e.equipment_health + 4)
                    self.employers["repair-yard"].revenue_month += spent
                    if self.is_v2:
                        self.v2_inv_month += spent

    def _run_monthly_credit_and_banks(self) -> None:
        europe_open = not self.partners["europe"].cut_off

        # 1. USNA Finance services European interbank credit line (5% APR)
        bu = self.banks["usna-finance"]
        if bu.europe_credit_line > 0 and europe_open:
            eu_intr = max(1, int(bu.europe_credit_line * (int(self.cal["banking"]["europe_credit_line_apr_bps"]["value"]) / 120000.0)))
            if bu.equity > eu_intr * 2:
                self._transfer("usna-finance", "europe", eu_intr, "europe-credit-interest")
                bu.interest_paid_total += eu_intr

        # 2. Deposit interest & bank payroll
        for bid, bank in self.banks.items():
            m_dep_rate = bank.apr_deposit_bps / 120000.0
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
                for h in self.houses.values():
                    if h.bank_id == bid and h.deposit > 0:
                        intr = int(h.deposit * m_dep_rate)
                        if intr > 0 and bank.equity > intr:
                            self._transfer(bid, h.account_id, intr, "deposit-interest")
                            bank.interest_paid_total += intr
            if bank.status == "receivership":
                continue
            bemp = self.employers[bid]
            pay = bemp.staff * bemp.wage * 26
            if bank.equity > pay * 2:
                dst = next((c for c in self.cohorts.values() if c.bank_id == bid and c.count > 0), None)
                if dst:
                    self._transfer(bid, dst.account_id, pay, "bank-payroll")

        # Freeze ALL write-offs/interest/payroll on a bank already in frozen receivership!
        for c in self.cohorts.values():
            if c.debt > 0 and c.count > 0:
                bank = self.banks[c.bank_id]
                if bank.status == "receivership":
                    continue
                intr = max(1, int(c.debt * (bank.apr_loan_bps / 120000.0)))
                paid_i = self._transfer(c.account_id, bank.id, intr, "loan-interest")
                bank.interest_income_total += paid_i
                prin_due = max(1, c.debt // 24)
                paid_p = self._repay_loan_principal(c.account_id, bank.id, prin_due, allow_savings=True)
                if paid_i < intr or paid_p < prin_due // 2:
                    c.missed_debt_months += 1
                    c.credit_score = max(15, c.credit_score - 8)
                    if c.missed_debt_months >= 3:
                        self._write_off_loan(c.account_id, bank.id, max(1, int(c.debt * 0.12)))
                        c.missed_debt_months = 0
                        c.default_cooldown_months = 6
                else:
                    c.missed_debt_months = max(0, c.missed_debt_months - 1)
                    c.credit_score = min(98, c.credit_score + 1)
                if c.default_cooldown_months > 0:
                    c.default_cooldown_months -= 1

            # 4. European share-collateral loan service & rare foreclosure!
            if c.europe_debt > 0 and c.count > 0:
                eu_i = max(1, int(c.europe_debt * (int(self.cal["banking"]["europe_share_loan_apr_bps"]["value"]) / 120000.0)))
                eu_p = max(1, c.europe_debt // 24)
                paid_e = self._transfer(c.account_id, "europe", eu_i + eu_p, "europe-share-repay") if europe_open else 0
                if paid_e > 0:
                    repay_p = min(c.europe_debt, max(0, paid_e - eu_i))
                    c.europe_debt -= repay_p
                    self.partners["europe"].trade_credit_net = max(0, self.partners["europe"].trade_credit_net - repay_p)
                    c.europe_missed_months = 0
                elif europe_open:
                    c.europe_missed_months += 1
                    if c.europe_missed_months >= 3 and c.collateral_shares > 0:
                        # European bank forecloses physical founding certificate!
                        take_sh = min(c.collateral_shares, c.shares, max(1, c.collateral_shares // 2))
                        if take_sh > 0:
                            moved = self.shares.transfer_some(c.account_id, "europe", take_sh, clear_proxy=True, new_serious=False)
                            if moved > 0:
                                c.shares -= moved
                                c.collateral_shares -= moved
                                rel = min(c.europe_debt, (c.europe_debt * moved) // max(1, take_sh))
                                c.europe_debt -= rel
                                self.partners["europe"].trade_credit_net = max(0, self.partners["europe"].trade_credit_net - rel)
                                self.foreclosures_to_europe += moved
                                self.shares.sales_from_ruin += moved
                                self._emit("share", "claims-exchange", [], ["usna-finance"],
                                           f"A European bank foreclosed {moved} founding share certificate(s) after unpaid collateral debt.")
                        c.europe_missed_months = 0

        for e in self.employers.values():
            if e.is_bank or e.debt <= 0:
                continue
            bank = self.banks[e.bank_id]
            if bank.status == "receivership":
                continue
            intr = max(1, int(e.debt * (bank.apr_loan_bps / 120000.0)))
            paid_i = self._transfer(e.id, bank.id, intr, "loan-interest")
            bank.interest_income_total += paid_i
            self._repay_loan_principal(e.id, bank.id, max(1, e.debt // 36))
            if paid_i < intr:
                if e.id == "ceres-council":
                    self.council_defaults_total += 1
                    self._write_off_loan(e.id, bank.id, max(1, e.debt // 20))
                    tax_cap = 2400 if self.is_v2 else 1600
                    self.tax_rate_income_bps = min(tax_cap, self.tax_rate_income_bps + 100)
                    self._emit("failure", e.place, [], [e.id, bank.id], f"Ceres Council defaulted on debt service to {bank.name}; taxes raised.")
                else:
                    e.debt_defaults += 1
                    if e.debt_defaults >= 3:
                        self._write_off_loan(e.id, bank.id, max(1, e.debt // 10))
                        e.debt_defaults = 0
            else:
                e.debt_defaults = max(0, e.debt_defaults - 1)

        # 6. Individual loan service (real missed payment / default / payoff recorded with named bank)
        for p in self.people.values():
            if p.debt <= 0:
                continue
            bank = self.banks[p.bank_id]
            intr = max(1, int(p.debt * (bank.apr_loan_bps / 120000.0)))
            paid_i = self._transfer(p.id, bank.id, intr, "loan-interest")
            bank.interest_income_total += paid_i
            if paid_i < intr:
                p.missed_debt_months += 1
                p.credit_score = max(10, p.credit_score - 8)
                self._note_choice(p, f"Missed interest payment ({paid_i}/{intr}) to {bank.name}; credit fell to {p.credit_score}.")
                if p.missed_debt_months >= 3:
                    wo = min(p.debt, max(1, p.debt // 2))
                    self._write_off_loan(p.id, bank.id, wo)
                    p.missed_debt_months = 0
                    p.credit_score = max(10, p.credit_score - 15)
                    self._note_choice(p, f"Defaulted on {bank.name} loan; {wo} scrip written off.")
            else:
                p.missed_debt_months = max(0, p.missed_debt_months - 1)
                prev_d = p.debt
                self._repay_loan_principal(p.id, bank.id, max(1, p.debt // 18), allow_savings=True)
                if prev_d > 0 and p.debt == 0:
                    p.credit_score = min(100, p.credit_score + 6)
                    self._note_choice(p, f"Repaid final debt balance to {bank.name}.")

        # 7. Bank CAR, APR spreads, receivership & recapitalization
        fam_cohorts = [c for c in self.cohorts.values() if c.shareholder and c.shares > 0]
        fam_houses = [h for h in self.houses.values() if not h.exited and h.shares > 0]
        tot_sh = sum(c.shares for c in fam_cohorts) + sum(h.shares for h in fam_houses)
        for bid, bank in self.banks.items():
            # If bank already in receivership with no recapitalizer, STOP trading/writing off into -500x CAR!
            if bank.status == "receivership":
                bank.in_receivership_days += 30
                self.employers[bid].status = "failed"
                self.employers[bid].cash = max(0, bank.equity)
                continue
            # Annualize YTD writeoffs accurately (avoid multiplying full-year sum by 12!)
            months_elapsed = max(1, ((self.day - 1) % 360) // 30 + 1)
            ann_def = (bank.writeoffs_year * (12.0 / months_elapsed)) / max(1, bank.loans + bank.writeoffs_year)
            if bank.update_rates_and_status(ann_def):
                self._emit("failure", self.employers[bid].place, [], [bid], f"{bank.name} fell below 2% CAR and entered receivership.")
            if bank.status == "receivership":
                need = max(1_000_000, int(bank.loans * 0.10) - bank.equity)
                if europe_open and bid == "usna-finance":
                    self._transfer("europe", bid, need, "bank-recap", allow_overdraft=True)
                    bank.recaps_total += 1
                    bank.status = "stressed"
                elif self.employers["ceres-council"].cash >= need:
                    self._transfer("ceres-council", bid, need, "bank-recap")
                    bank.owners = {"ceres-council": 50, "families": 50}
                    bank.recaps_total += 1
                    bank.status = "stressed"
                elif europe_open:
                    self._transfer("europe", bid, need, "bank-recap", allow_overdraft=True)
                    bank.owners = {"europe": 40, "families": 60}
                    bank.recaps_total += 1
                    bank.status = "stressed"
                    self._emit("business", self.employers[bid].place, [], [bid], f"European banks recapitalized {bank.name} with {need:,} scrip for a 40% stake.")
                else:
                    # Orderly wind-up/freeze when external recap is cut off: clamp further loss generation,
                    # preserve depositor records, halt new lending & dividends cleanly!
                    self._emit("failure", self.employers[bid].place, [], [bid], f"{bank.name} entered frozen resolution with no available recapitalizer.")
            elif bank.car() > 0.14 and self.day % 90 == 0:
                excess = bank.equity - int(bank.loans * 0.125)
                div = max(0, excess // 4)
                if div > 0:
                    for ok, pct in bank.owners.items():
                        part = (div * pct) // 100
                        if part <= 0:
                            continue
                        if ok in ("america", "europe") and not self.partners[ok].cut_off and europe_open:
                            self._transfer(bid, ok, part, "bank-dividend")
                        elif ok == "families" and tot_sh > 0:
                            for c in fam_cohorts:
                                sh_p = (part * c.shares) // tot_sh
                                if sh_p > 0:
                                    self._transfer(bid, c.account_id, sh_p, "bank-dividend")
                            for h in fam_houses:
                                sh_p = (part * h.shares) // tot_sh
                                if sh_p > 0:
                                    self._transfer(bid, h.account_id, sh_p, "bank-dividend")
                        elif ok in self.employers and not self.employers[ok].is_bank:
                            self._transfer(bid, ok, part, "bank-dividend")

            self.employers[bid].status = "open" if bank.status == "open" else ("strained" if bank.status == "stressed" else "failed")
            self.employers[bid].cash = max(0, bank.equity)
            if self.day % 360 == 0:
                bank.writeoffs_year = 0

        # 8. Endogenous demand-driven lending (CAR-throttled; Europe cutoff freezes new USNA external credit!)
        for c in self.cohorts.values():
            if c.count <= 0 or c.default_cooldown_months > 0 or c.credit_score < 55 or c.trade == "dependent":
                continue
            bank = self.banks[c.bank_id]
            mult = bank.credit_multiplier()
            if c.bank_id == "usna-finance" and not europe_open:
                mult *= 0.45  # USNA branch loses European funding line!
            if mult <= 0.0:
                continue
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
            if e.bank_id == "usna-finance" and not europe_open:
                mult *= 0.45
            if mult <= 0.0:
                continue
            payroll_mo = e.staff * e.wage * 26
            if e.kind == "council" or e.debt_defaults > 0 or e.profit_month <= 0:
                continue
            wc_thresh = payroll_mo if self.is_v2 else (payroll_mo // 2)
            if e.cash < wc_thresh and e.debt < e.fixed_capital:
                need = int(min(wc_thresh, (e.fixed_capital - e.debt) // 4) * mult)
                est_intr_mo = int((e.debt + need) * (bank.apr_loan_bps / 120000.0))
                if need > 1000 and e.profit_month >= int(est_intr_mo * 1.2):
                    self._issue_loan(bank.id, e.id, need)
                    self.loans_issued_total += 1
                    self.loans_month += 1
            elif self.is_v2 and e.debt < (e.fixed_capital * 4) // 10 and e.profit_month > payroll_mo // 4 and bank.car() >= 0.11:
                # Realistic CapEx expansion borrowing: bounded by 2x monthly depreciation & 40% LTV
                # (prevents 5B+/yr fake debt-to-dividend loop inflating top10 & loans)
                cap_room = max(0, (e.fixed_capital * 4) // 10 - e.debt)
                capex_need = int(min(e.depreciation_per_day * 60, cap_room // 6, e.profit_month) * mult)
                est_intr_mo = int((e.debt + capex_need) * (bank.apr_loan_bps / 120000.0))
                if capex_need > 50_000 and e.profit_month >= int(est_intr_mo * 2.0) and self.employers["ring-builders"].status != "failed":
                    if self._issue_loan(bank.id, e.id, capex_need) == capex_need:
                        spent = self._transfer(e.id, "ring-builders", capex_need, "capex-expansion")
                        e.fixed_capital += spent
                        self.employers["ring-builders"].revenue_month += spent
                        self.v2_inv_month += spent
                        self.loans_issued_total += 1
                        self.loans_month += 1

    # ------------------------------------------------------------------
    # Inelastic American Long-Life Drugs & European Collateral Borrowing
    # ------------------------------------------------------------------
    def _run_monthly_drugs_and_health(self) -> None:
        dg = self.goods["drugs"]
        price = dg.price
        price_ratio = max(0.5, price / max(1, dg.base_price))
        demand_mult = min(1.05, max(0.55, price_ratio ** -0.22))
        europe_open = not self.partners["europe"].cut_off
        short_any = False

        for c in self.cohorts.values():
            if not c.on_drugs or c.count <= 0:
                continue
            want = max(1, int(c.count * 1.2 * demand_mult))
            need_cash = want * price
            if c.money < need_cash and c.deposit > 0:
                pull = min(c.deposit, need_cash - c.money)
                c.deposit -= pull
                c.money += pull
            # Founding families short on cash for American doses can borrow from Europe against shares (rare)!
            if c.shareholder and c.money < need_cash and europe_open and (c.shares - c.collateral_shares) >= 1:
                short_cash = need_cash - c.money
                if c.europe_debt < c.shares * 60_000 and self.rng.random() < 0.08:
                    pledge = max(1, min(c.shares - c.collateral_shares, max(1, short_cash // 30_000)))
                    self._issue_europe_share_loan(c, min(short_cash, pledge * 30_000), pledge)
            afford = c.money // max(1, price)
            got = self._consume_good("drugs", min(want, afford))
            if got > 0:
                self._transfer(c.account_id, "clinic-spinning-ward", got * price, "long-life-drugs")
                self.employers["clinic-spinning-ward"].revenue_month += got * price
            cov_now = got / max(1, want)
            if cov_now < 0.8:
                short_any = True
            c.drug_coverage = max(0.0, min(1.0, c.drug_coverage * 0.72 + cov_now * 0.28))

            # Missing American long-life drugs resumes ORDINARY aging (NOT sudden 17%/yr mass death!)
            if c.drug_coverage < 0.75:
                gap = 0.75 - c.drug_coverage
                rate = gap * (float(self.cal["demographics_and_dynamics"]["drug_missed_death_old_monthly"]["value"]) if c.age_band == "old" else float(self.cal["demographics_and_dynamics"]["drug_missed_death_other_monthly"]["value"]))
                extra_deaths = int(c.count * rate)
                if extra_deaths > 0 and extra_deaths < c.count:
                    self._apply_cohort_deaths(c, extra_deaths, from_drugs=True)

        for p in self.people.values():
            if not p.on_drugs or p.doing == "away":
                continue
            if p.money < price and p.deposit > 0:
                pull = min(p.deposit, price - p.money)
                p.deposit -= pull
                p.money += pull
            if p.money >= price and self._consume_good("drugs", 1) > 0:
                self._transfer(p.id, "clinic-spinning-ward", price, "long-life-drugs")
                p.drug_coverage = min(1.0, p.drug_coverage + 0.18)
            else:
                p.drug_coverage = max(0.0, p.drug_coverage - 0.12)
                if p.drug_coverage < 0.6:
                    p.health = max(15, p.health - 4)

        # Basic medicine from Europe (everyone needs it; shortage triggers illness & lost shifts!)
        med_g = self.goods["medicine"]
        med_price = med_g.price
        med_short_cohorts = False
        for c in self.cohorts.values():
            if c.count <= 0:
                continue
            med_need = max(1, c.count // 3)
            got_m = self._consume_good("medicine", min(med_need, c.money // max(1, med_price)))
            if got_m > 0:
                self._transfer(c.account_id, "clinic-spinning-ward", got_m * med_price, "basic-medicine")
                self.employers["clinic-spinning-ward"].revenue_month += got_m * med_price
            if got_m < med_need:
                med_short_cohorts = True
        if med_short_cohorts:
            # Missing basic medicine causes elevated illness & lost productivity (~4% monthly shift loss)
            self.illness_month += 1
            for e in self.employers.values():
                if not e.is_bank and e.status == "open" and e.staff > 5:
                    e.cost_month += (e.staff * e.wage) // 2

        if short_any:
            self.drug_shortage_months += 1

    def _apply_cohort_deaths(self, c: Cohort, deaths: int, from_drugs: bool = False) -> None:
        take = min(deaths, c.count - 1)
        if take <= 0:
            return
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
    def _run_v2_port_traffic_day(self) -> None:
        """Daily ship arrivals derived from port.py ship classes & separate traffic_scale."""
        if self.partners["europe"].cut_off:
            return
        ps = self.port_state
        ref = self.employers["occator-refinery"]
        pt_price = self.goods["parts"].price
        w_price = self.goods["water"].price
        pr_price = self.goods["propellant"].price
        ice_open = (not self._is_ice_export_paused()) and ref.status != "failed"
        wc = self.water_contract

        for sc in DEFAULT_SHIP_CLASSES:
            pt = self.partners[sc.owner_partner]
            if pt.cut_off:
                continue
            share = ps.traffic_share.get(sc.id, 1.0)
            base_d = (sc.calls_per_year / 365.0) * ps.traffic_scale * self.belt_demand_wave * pt.credit_tightness()
            eff_d = base_d * share
            if base_d > eff_d:
                ps.calls_lost_total += int(round(base_d - eff_d))
            acc = ps.call_accum.get(sc.id, 0.0) + eff_d
            n_calls = int(acc)
            ps.call_accum[sc.id] = acc - n_calls
            if n_calls <= 0:
                continue
            ps.calls_total += n_calls
            ps.calls_month += n_calls

            # 1. Ship propellant & water purchases (real buyers!)
            if ice_open:
                prop_q = n_calls * sc.prop_t
                if prop_q > 0 and pr_price <= pt.import_ceilings.get("propellant", 60):
                    got_pr = self._consume_good("propellant", prop_q)
                    if got_pr > 0:
                        paid_pr = self._transfer(sc.owner_partner, ref.id, got_pr * pr_price, "port-propellant")
                        ref.revenue_today += paid_pr
                        ref.revenue_month += paid_pr
                        pt.exports_to_partner_total += paid_pr
                        ps.prop_shipped_t += got_pr
                        ps.water_rev_total += paid_pr
                        self.water_export_margin_month += max(0, got_pr * (pr_price - self.goods["propellant"].unit_cost))
                wat_q = n_calls * sc.water_t
                if wat_q > 0:
                    # Honor American Water Agreement discount on American ships if still active
                    use_treaty = bool(wc and wc.active and sc.owner_partner == "america" and wc.called_this_year < wc.yearly_quota)
                    unit_wp = wc.fixed_price if use_treaty else w_price
                    if use_treaty or w_price <= pt.import_ceilings.get("water", 45):
                        got_w = self._consume_good("water", wat_q)
                        if got_w > 0:
                            paid_w = self._transfer(sc.owner_partner, ref.id, got_w * unit_wp, "port-water")
                            ref.revenue_today += paid_w
                            ref.revenue_month += paid_w
                            pt.exports_to_partner_total += paid_w
                            ps.water_shipped_t += got_w
                            ps.water_rev_total += paid_w
                            self.water_export_margin_month += max(0, got_w * (unit_wp - self.goods["water"].unit_cost))
                            if use_treaty and wc:
                                wc.called_this_year += got_w
                                wc.total_called += got_w

            # 2. Bottom-up port service fees paid to real Ceres port firms (discounted up to -15% when idle)
            fees = sc.call_fees(part_price=pt_price)
            bd = ps.berth_discount
            for dst_id, amt in (
                ("repair-yard", fees["repair"] * n_calls),
                ("hiring-hall", int(fees["cargo"] * n_calls * bd)),
                ("belt-crews", (fees["crew"] * n_calls * 40) // 100),
                ("retail-guild", (fees["crew"] * n_calls * 35) // 100),
                ("commons-guild", (fees["crew"] * n_calls * 25) // 100),
                ("claims-houses", fees["broker"] * n_calls),
                ("port-office", int((fees["berth"] * n_calls * 70) // 100 * bd)),
                ("clinic-spinning-ward", (fees["berth"] * n_calls * 30) // 100),
            ):
                fe = self.employers.get(dst_id)
                if amt > 0 and fe and fe.status != "failed":
                    paid_s = self._transfer(sc.owner_partner, dst_id, amt, "port-service")
                    fe.revenue_today += paid_s
                    fe.revenue_month += paid_s
                    pt.exports_to_partner_total += paid_s
                    ps.port_rev_total += paid_s
                    self.v2_exports_month += paid_s
            self.hh_cargo_day += float(n_calls * max(1, sc.cargo_t))

        # 3. Non-call port exports (major drydock refits, Belt crew charters, clearing brokerage)
        avg_sh = ps.avg_traffic_share()
        reason_map = {
            "major-refits": "port-refit",
            "crew-charters": "crew-charter",
            "clearing-broke": "port-clearing",
        }
        for nid, (payer_id, payee_id, base_d) in DEFAULT_NON_CALL_EXPORTS_DAILY.items():
            pt = self.partners[payer_id]
            fe = self.employers.get(payee_id)
            if pt.cut_off or not fe or fe.status == "failed":
                continue
            amt = int(base_d * ps.traffic_scale * avg_sh * self.belt_demand_wave * pt.credit_tightness())
            if amt > 0:
                paid_n = self._transfer(payer_id, payee_id, amt, reason_map.get(nid, "port-export-contract"))
                fe.revenue_today += paid_n
                fe.revenue_month += paid_n
                pt.exports_to_partner_total += paid_n
                ps.non_call_rev_total += paid_n
                ps.port_rev_total += paid_n
                self.v2_exports_month += paid_n

    def _run_monthly_cohort_life(self) -> None:
        for e in self.employers.values():
            if e.status == "failed" or e.is_bank:
                continue
            openings = max(0, e.target_staff - e.staff)
            payroll_mo = max(1, e.staff * e.wage * 26)
            runway_days = e.cash / max(1, e.staff * e.wage) if e.staff > 0 else 999.0
            if openings == 0 and e.id != "hiring-hall" and e.profit_month > payroll_mo // 3 and e.kind in ("refinery", "power", "vats", "yard", "port", "clinic", "housing"):
                # Expand faster when a utility's own good is running low (real capacity investment!)
                u_short = False
                if self.is_v2 and e.id in ("ceres-power", "occator-refinery"):
                    ug = self.goods["power"] if e.id == "ceres-power" else self.goods["propellant"]
                    u_short = ug.stock < max(1, int(ug.used_per_day * ug.target_days * 0.85))
                grow_m = 1.04 if u_short else 1.006
                e.target_staff = int(e.target_staff * grow_m) + (1 if e.target_staff < 200 else 0)
            # Hiring hall & port/power floors scale with active port traffic so a smaller port stays solvent
            if e.id == "hiring-hall":
                if self.is_v2:
                    hh_scale = max(0.35, self.port_state.traffic_scale * self.port_state.avg_traffic_share())
                    e.min_staff = max(10, int(self.expected_population * 0.015 * hh_scale))
                    e.target_staff = max(e.min_staff, int(self.expected_population * 0.029 * hh_scale))
                else:
                    e.target_staff = max(e.min_staff, int(self.hh_cargo_ewma / float(self.cal["productivity"]["hiring_cargo_equiv_per_worker_day"]["value"])))
                self.hh_cargo_revenue_month = 0
            elif self.is_v2 and e.id == "ceres-power":
                pw_scale = max(0.35, self.port_state.traffic_scale * self.port_state.avg_traffic_share())
                e.min_staff = max(10, int(self.expected_population * 0.004 * pw_scale))
            elif self.is_v2 and e.id == "occator-refinery" and e.status == "open":
                occ_floor = int(self.expected_population * 0.003 * max(0.5, self.port_state.traffic_scale * self.port_state.avg_traffic_share()))
                e.target_staff = max(e.target_staff, occ_floor)
            # Raise wages when short-staffed OR (v2) when profitable and flush with idle cash!
            # (small non-cohort desks like deck-housing won't compound wages forever on 1 missing clerk!)
            hirable_cohort = e.id in TRADE_TO_EMPLOYER.values()
            cash_rich_bargain = self.is_v2 and hirable_cohort and e.cash > payroll_mo * 4 and e.profit_month > payroll_mo // 4 and e.wage < int(e.base_wage * 1.45)
            open_thresh = max(0, e.target_staff // (40 if self.is_v2 else 25))
            if (hirable_cohort and openings > open_thresh and e.profit_month >= 0 and runway_days >= 18) or cash_rich_bargain:
                bump = max(1, int(e.wage * 0.02))
                e.wage += bump
                if bump >= 2 and self.rng.random() < 0.35:
                    self._emit("wage", e.place, [], [e.id], f"{e.name} raised pay to {e.wage} scrip/day to fill {openings:,} openings.")
            elif (runway_days < 12 or e.profit_month < 0) and e.kind != "council":
                if e.target_staff > e.min_staff:
                    e.target_staff = max(e.min_staff, int(e.target_staff * 0.98))
                if e.wage > max(26, int(e.base_wage * 0.72)):
                    e.wage = max(26, e.wage - max(1, e.wage // 40))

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

        if len(hiring_trades) >= 2:
            best_w, best_tr, best_e = hiring_trades[0]
            if best_e.staff < best_e.target_staff:
                for c in list(self.cohorts.values()):
                    if c.trade in ("unemployed", "dependent", best_tr) or c.count < 500 or best_e.staff >= best_e.target_staff:
                        continue
                    cur_eid = TRADE_TO_EMPLOYER.get(c.trade)
                    if cur_eid and cur_eid in self.employers and best_w >= int(self.employers[cur_eid].wage * 1.07):
                        sw = min(best_e.target_staff - best_e.staff, int(c.count * 0.03))
                        if sw > 0:
                            dst = self._ensure_cohort(c.ring, best_tr, c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                            moved = self._move_cohort_people(c, dst, sw, transfer_shares=c.shareholder)
                            self.employers[cur_eid].staff = max(0, self.employers[cur_eid].staff - moved)
                            best_e.staff += moved
                            self.job_switches_month += moved

        # v2 cohort quits: ~2.0%/month in low-unemployment good times, falling to ~0.6%/month in slumps
        if self.is_v2:
            emp_tot = sum(c.employed for c in self.cohorts.values()) + sum(1 for p in self.people.values() if p.employer)
            un_tot = sum(c.count for c in self.cohorts.values() if c.trade == "unemployed")
            ur = un_tot / max(1, emp_tot + un_tot)
            quit_rate = max(0.006, min(0.022, 0.022 - max(0.0, ur - 0.06) * 0.13))
            # Prefer moving quitters directly to the best-paying open firm (job-to-job); remainder enter seeking
            open_q = [(e.wage, tr, e) for tr, eid in TRADE_TO_EMPLOYER.items() if eid and eid in self.employers for e in (self.employers[eid],) if e.status == "open" and e.staff < e.target_staff]
            open_q.sort(key=lambda t: -t[0])
            for c in list(self.cohorts.values()):
                if c.trade in ("unemployed", "dependent") or c.employed < 100:
                    continue
                cur_eid = TRADE_TO_EMPLOYER.get(c.trade)
                cur_e = self.employers.get(cur_eid) if cur_eid else None
                if not cur_e:
                    continue
                q_n = int(c.employed * quit_rate * (0.75 + self.rng.random() * 0.50))
                if q_n <= 0:
                    continue
                # Find higher-paying or equal-tier open berth; otherwise worker briefly enters unemployed
                target_slot = next(((tr, e) for w, tr, e in open_q if tr != c.trade and e.staff < e.target_staff and w >= cur_e.wage), None)
                if target_slot is not None:
                    tr_d, e_d = target_slot
                    take = min(q_n, e_d.target_staff - e_d.staff)
                    if take > 0:
                        dst = self._ensure_cohort(c.ring, tr_d, c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                        moved = self._move_cohort_people(c, dst, take, transfer_shares=c.shareholder)
                        cur_e.staff = max(0, cur_e.staff - moved)
                        e_d.staff += moved
                        self.quits_month += moved
                        self.quits_total += moved
                        self.job_switches_month += moved
                else:
                    # Voluntary exit into seeking (smaller slice: 1/4 of quit rate when no immediate better berth)
                    vol_n = max(0, q_n // 4)
                    if vol_n > 0:
                        dst = self._ensure_cohort(c.ring, "unemployed", c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                        moved = self._move_cohort_people(c, dst, vol_n, transfer_shares=c.shareholder)
                        cur_e.staff = max(0, cur_e.staff - moved)
                        self.quits_month += moved
                        self.quits_total += moved

        # Households respond BEFORE hitting zero: downgrade ring when liquid buffer < 25 days rent,
        # upgrade only when buffer > 120 days rent AND wage comfortably clears essentials!
        fp_now = self.goods["food"].price
        for c in list(self.cohorts.values()):
            if c.count < 200 or c.trade == "dependent":
                continue
            pc = (c.money + c.deposit) // c.count
            r_idx = RING_LADDER.index(c.ring)
            cur_rent = c.rent_per_day
            if r_idx < 3:
                next_ring = RING_LADDER[r_idx + 1]
                next_rent = self.rent_by_ring[next_ring]
                eid = TRADE_TO_EMPLOYER.get(c.trade)
                w_day = (self.employers[eid].wage * 6 // 7) if (eid and eid in self.employers) else 0
                if pc > next_rent * 120 and (c.shareholder or w_day >= next_rent + fp_now * 2 + 6):
                    dst = self._ensure_cohort(next_ring, c.trade, c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                    self._move_cohort_people(c, dst, max(1, int(c.count * 0.025)), transfer_shares=c.shareholder)
                    continue
            if r_idx > 0 and pc < cur_rent * 25:
                dst = self._ensure_cohort(RING_LADDER[r_idx - 1], c.trade, c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                self._move_cohort_people(c, dst, max(1, int(c.count * 0.08)), transfer_shares=c.shareholder)

        # Surplus wealth spending routed through real competing local firms/ventures (NO 12k cap, NO subsidy!)
        for c in self.cohorts.values():
            if c.count <= 0 or c.trade == "dependent":
                continue
            pc = (c.money + c.deposit) // c.count
            if pc > 4500 and c.money > c.count * 1200:
                spend = (c.money - c.count * 1000) // 14
                for dst_id, amt, rsn in (
                    ("ring-housing", (spend * 35) // 100, "housing-upgrade"),
                    ("clinic-spinning-ward", (spend * 30) // 100, "private-clinic"),
                    ("ceres-vats", (spend * 18) // 100, "luxury-food"),
                ):
                    got = self._transfer(c.account_id, dst_id, amt, rsn)
                    self.employers[dst_id].revenue_month += got
                self._route_local_spending(c.account_id, c.ring, (spend * 7) // 100, "food", "luxury-local", fallback_id="wanjiru-counter")
                self._route_local_spending(c.account_id, c.ring, (spend * 5) // 100, "bots", "bot-purchase", fallback_id="emeka-bots")
                if not self.partners["america"].cut_off and not self.partners["europe"].cut_off:
                    self._transfer(c.account_id, "america", (spend * 5) // 100, "american-luxury")

        # Also route a small slice of everyday discretionary spending from comfortably employed non-shareholder cohorts
        # (existing living budget redirected toward local food stalls / repair / courier shops, never created cash!)
        for c in self.cohorts.values():
            if c.shareholder or c.count <= 0 or c.trade in ("unemployed", "dependent"):
                continue
            pc = (c.money + c.deposit) // c.count
            if pc > 600 and c.money > c.count * 350:
                local_budget = min(c.money // 20, c.count * 4)
                if local_budget > 0:
                    self._route_local_spending(c.account_id, c.ring, local_budget, "food", "local-stall", fallback_id="wanjiru-counter")

        self._recount_staff()

    def _init_leading_houses(self) -> None:
        """Carve 60 leading founding houses out of shareholder cohorts with exact conservation."""
        sh_cohorts = sorted(
            (c for c in self.cohorts.values() if c.shareholder and c.shares > 0 and c.count > 0),
            key=lambda c: -c.shares,
        )
        if not sh_cohorts:
            return
        used_names: set[str] = set()
        reserved: dict[str, int] = {}
        h_ids = [f"house-{i + 1:02d}" for i in range(DEFAULT_HOUSE_COUNT)]
        ci = 0
        for idx, hid in enumerate(h_ids):
            # Pick a source cohort with enough shares left to carve DEFAULT_SHARES_PER_HOUSE
            src = None
            for _ in range(len(sh_cohorts)):
                cand = sh_cohorts[ci % len(sh_cohorts)]
                ci += 1
                if cand.shares - reserved.get(cand.id, 0) >= DEFAULT_SHARES_PER_HOUSE:
                    src = cand
                    break
            if src is None:
                break
            take_sh = DEFAULT_SHARES_PER_HOUSE
            frac_num = take_sh
            frac_den = max(1, src.shares - reserved.get(src.id, 0))
            m_take = (src.money * frac_num) // frac_den
            d_take = (src.deposit * frac_num) // frac_den
            db_take = (src.debt * frac_num) // frac_den
            src.money -= m_take
            src.deposit -= d_take
            src.debt -= db_take
            # Keep src.shares intact until _register_house_shares() moves them out of ShareRegistry
            reserved[src.id] = reserved.get(src.id, 0) + take_sh
            head, hname = make_house_name(self.rng, used_names)
            age = self.rng.randint(38, 86)
            rivals = [h_ids[(idx + off) % len(h_ids)] for off in (1, 2)]
            self.houses[hid] = House(
                id=hid, name=hname, head_name=head, head_age=age,
                ring="outer" if idx % 3 != 0 else "middle",
                bank_id=src.bank_id, shares=take_sh,
                cash=m_take, deposit=d_take, debt=db_take,
                heirs=self.rng.randint(1, 4), dependents=self.rng.randint(2, 8),
                elder_grip=round(0.25 + 0.65 * max(0.0, (age - 38) / 48.0) * (0.5 + 0.5 * self.rng.random()), 3),
                clients=self.rng.randint(90, 290),
                proxied_votes=self.rng.randint(5, 45),
                standing=round(42.0 + self.rng.random() * 38.0, 2),
                threat=round(self.rng.random() * 14.0, 2),
                rivals=rivals,
                miserliness=round(self.rng.random(), 3),
                ambition=round(self.rng.random(), 3),
                risk_appetite=round(self.rng.random(), 3),
                civic_sense=round(self.rng.random(), 3),
                patience=round(0.25 + self.rng.random() * 0.75, 3),
            )
            # Track how many shares to transfer out of src once ShareRegistry is built
            src_key = src.account_id
            self.houses[hid].spend_by_cat["_src_acct"] = 0  # marker cleared in _register_house_shares
            self._house_init_sources = getattr(self, "_house_init_sources", {})
            self._house_init_sources[hid] = (src_key, idx % 2 == 0)

    def _register_house_shares(self) -> None:
        srcs = getattr(self, "_house_init_sources", {})
        for hid, h in self.houses.items():
            h.spend_by_cat.pop("_src_acct", None)
            src_acct, is_ser = srcs.get(hid, ("", True))
            if src_acct:
                moved = self.shares.transfer_some(src_acct, h.account_id, h.shares, clear_proxy=False, new_serious=is_ser)
                h.shares = moved
                cid = src_acct[7:] if src_acct.startswith("cohort:") else ""
                if cid in self.cohorts:
                    self.cohorts[cid].shares = max(0, self.cohorts[cid].shares - moved)
        self._house_init_sources = {}

    def _run_monthly_houses(self) -> None:
        """Each leading house reacts to its own state, rivals, clients, heirs, standing & threat.

        Strictly never reads median_savings, top_tenth_share, or any evaluation metric.
        """
        active = [h for h in self.houses.values() if not h.exited]
        if not active:
            return
        pressures = self.house_pressures
        peer_st_avg = sum(h.standing for h in active) / len(active)
        peer_cl_avg = sum(h.clients for h in active) / len(active)
        # Strictly local visible signals (jobless crowd at hiring hall & noodle price at counter)
        emp_pop = sum(c.employed for c in self.cohorts.values()) + sum(1 for p in self.people.values() if p.employer)
        unemp_pop = sum(c.count for c in self.cohorts.values() if c.trade == "unemployed")
        local_ur = unemp_pop / max(1, emp_pop + unemp_pop)
        food_g = self.goods["food"]
        food_stress = max(0.0, (food_g.price - food_g.base_price) / max(1, food_g.base_price))
        europe_open = not self.partners["europe"].cut_off
        unemp_cohorts = [c for c in self.cohorts.values() if not c.shareholder and c.trade == "unemployed" and c.count > 0]
        small_sh_cohorts = [c for c in self.cohorts.values() if c.shareholder and not c.serious and (c.shares - c.proxied_shares) > 0]
        open_local_firms = [e for e in self.employers.values() if not e.is_bank and e.status != "failed" and e.kind != "council" and e.staff > 0]
        temp_pool = max(100, unemp_pop // 2 + 200)

        for h in active:
            # 1. Service existing house bank debt (failure lets a company take debt + proxy vote!)
            bank = self.banks[h.bank_id]
            if h.debt > 0 and bank.status != "receivership":
                intr = max(1, int(h.debt * (bank.apr_loan_bps / 120000.0)))
                if h.cash < intr and h.deposit > 0:
                    pull = min(h.deposit, intr - h.cash)
                    h.deposit -= pull
                    h.cash += pull
                paid_i = self._transfer(h.account_id, bank.id, intr, "loan-interest")
                bank.interest_income_total += paid_i
                if paid_i < intr:
                    h.missed_debt_months += 1
                    h.standing = max(0.0, h.standing - 3.0)
                    if h.missed_debt_months >= 3:
                        # Company takes over unpaid slice in return for proxy votes (existing share rules!)
                        taker_id = "usna-finance" if (not self.partners["america"].cut_off and europe_open and self.rng.random() < 0.5) else "occator-refinery"
                        take_sh = max(1, min(h.shares // 4, max(1, h.debt // 25_000)))
                        wo = min(h.debt, max(1, h.debt // 3))
                        self._write_off_loan(h.account_id, bank.id, wo)
                        if take_sh > 0 and h.shares >= take_sh:
                            got_px = self.shares.grant_proxy(h.account_id, take_sh, taker_id, self.day + 730)
                            if got_px > 0:
                                h.proxied_votes = max(0, h.proxied_votes - got_px)
                                self._emit(
                                    "share", "claims-exchange", [], [taker_id],
                                    f"{h.name} defaulted on house debt; {taker_id} took {got_px} proxy votes.",
                                )
                        h.missed_debt_months = 0
                else:
                    h.missed_debt_months = max(0, h.missed_debt_months - 1)
                    self._repay_loan_principal(h.account_id, bank.id, max(1, h.debt // 36), allow_savings=True)

            # 2. Monthly aging & pressure updates (standing fades, clients drift, threat rises on hunger+wealth)
            if self.day % 360 == 0:
                h.head_age += 1
                if h.head_age >= 88 and self.rng.random() < 0.30:
                    h.head_name = generate_name(self.rng)
                    h.head_age = self.rng.randint(28, 44)
                    h.elder_grip = round(0.2 + 0.3 * self.rng.random(), 3)
                    h.standing = max(0.0, h.standing - 5.0)
            if pressures.get("standing", True):
                h.standing = max(0.0, h.standing * 0.96)
            if pressures.get("clients", True):
                # Clients leave if standing or occasions lag behind peers
                if h.standing < peer_st_avg * 0.85 or h.strike_months > 0:
                    lost = min(h.clients, max(1, h.clients // 18))
                    h.clients -= lost
                    h.proxied_votes = max(0, h.proxied_votes - max(0, lost // 12))
            if pressures.get("threat", True):
                vis_wealth = h.wealth / max(1.0, h.shares * 1500.0)
                add_t = (local_ur * 5.0 + food_stress * 6.0) * min(2.5, max(0.2, vis_wealth))
                if pressures.get("hoarding_risk", True) and h.last_spend_month > 2:
                    add_t += min(4.0, h.wealth / 15_000_000.0)
                h.threat = min(100.0, max(0.0, h.threat * 0.92 + add_t))
                if h.threat >= 65.0 and self.rng.random() < 0.15:
                    h.strike_months += 1
                    h.standing = max(0.0, h.standing - 2.5)
                else:
                    h.strike_months = max(0, h.strike_months - 1)
            else:
                h.threat = 0.0
                h.strike_months = 0

            # 3. Choose best option from expected marginal value (NO hardcoded splurge fraction!)
            apr_adj = bank.apr_loan_bps - int(min(200, h.standing * 2.0)) if pressures.get("standing", True) else bank.apr_loan_bps
            choice, budget = choose_house_action(
                h,
                peer_standing_avg=peer_st_avg,
                peer_clients_avg=peer_cl_avg,
                local_unemp_rate=local_ur,
                local_food_stress=food_stress,
                air_health=self.air_health,
                bank_apr_bps=max(200, apr_adj),
                europe_open=europe_open,
                pressures=pressures,
                rng=self.rng,
                event_weights=self.house_event_weights,
            )

            if choice == "hoard" or budget <= 0:
                h.last_spend_month += 1
                # Sweep excess idle cash into bank deposit cleanly
                if h.cash > 250_000:
                    mv = (h.cash - 200_000) // 2
                    h.cash -= mv
                    h.deposit += mv
                continue

            # Pull from deposit or borrow if ambitious house spends past liquid cash
            if h.cash < budget and h.deposit > 0:
                pull = min(h.deposit, budget - h.cash)
                h.deposit -= pull
                h.cash += pull
            if h.cash < budget and choice in ("event_sponsorship", "venture_loan", "debt_vote_buy") and h.risk_appetite > 0.55 and bank.status != "receivership":
                debt_cap = h.shares * 28_000
                need = min(budget - h.cash, max(0, debt_cap - h.debt))
                if need >= 10_000 and bank.credit_multiplier() > 0.0:
                    self._issue_loan(bank.id, h.account_id, need)

            budget = min(budget, h.cash)
            if budget <= 0:
                h.last_spend_month += 1
                continue

            paid_tot = 0
            if choice == "living_staff":
                for dst, pct in (("ring-housing", 45), ("retail-guild", 35), ("commons-guild", 20)):
                    e = self.employers.get(dst)
                    if e and e.status != "failed":
                        got = self._transfer(h.account_id, dst, (budget * pct) // 100, "house-living")
                        e.revenue_month += got
                        paid_tot += got
                        self.v2_cons_month += got
                h.standing = min(100.0, h.standing + 1.2)
            elif choice == "grown_food":
                for dst, pct in (("ceres-vats", 50), ("ring-transit", 25), ("belt-works", 25)):
                    e = self.employers.get(dst)
                    if e and e.status != "failed":
                        got = self._transfer(h.account_id, dst, (budget * pct) // 100, "house-goods")
                        e.revenue_month += got
                        paid_tot += got
                        self.v2_cons_month += got
                h.standing = min(100.0, h.standing + 0.8)
            elif choice == "drugs":
                cl = self.employers.get("clinic-spinning-ward")
                if cl and cl.status != "failed":
                    got = self._transfer(h.account_id, cl.id, budget, "house-drugs")
                    cl.revenue_month += got
                    paid_tot += got
            elif choice == "art_education":
                for dst, pct in (("ceres-academy", 55), ("commons-guild", 45)):
                    e = self.employers.get(dst)
                    if e and e.status != "failed":
                        got = self._transfer(h.account_id, dst, (budget * pct) // 100, "house-art-edu")
                        e.revenue_month += got
                        paid_tot += got
                h.standing = min(100.0, h.standing + 3.0)
                h.elder_grip = max(0.05, h.elder_grip - 0.02)
            elif choice == "venture_loan" and open_local_firms:
                tgt = open_local_firms[self.rng.randrange(len(open_local_firms))]
                paid_tot = self._transfer(h.account_id, tgt.id, budget, "house-venture")
                tgt.revenue_month += paid_tot
                self.v2_inv_month += paid_tot
                h.standing = min(100.0, h.standing + 1.5)
            elif choice == "debt_vote_buy" and small_sh_cohorts:
                tc = small_sh_cohorts[self.rng.randrange(len(small_sh_cohorts))]
                paid_tot = self._transfer(h.account_id, tc.account_id, budget, "house-vote-advance")
                gain_v = max(1, paid_tot // max(500, self.last_water_royalty_per_share * 10 + 400))
                h.proxied_votes += gain_v
                h.clients += max(1, gain_v * 2)
                h.standing = min(100.0, h.standing + 1.0)
            elif choice == "gifts_clients" and unemp_cohorts:
                tc = unemp_cohorts[self.rng.randrange(len(unemp_cohorts))]
                paid_tot = self._transfer(h.account_id, tc.account_id, budget, "house-client-gift")
                h.clients = min(600, h.clients + max(2, paid_tot // 500))
                h.standing = min(100.0, h.standing + 2.8)
                h.threat = max(0.0, h.threat - min(18.0, paid_tot / 40_000.0))
            elif choice == "public_works":
                for dst, pct in (("ring-builders", 45), ("repair-yard", 35), ("ishaan-air-plant", 20)):
                    e = self.employers.get(dst)
                    if e and e.status != "failed":
                        got = self._transfer(h.account_id, dst, (budget * pct) // 100, "house-public-works")
                        e.revenue_month += got
                        paid_tot += got
                        self.v2_inv_month += got
                h.standing = min(100.0, h.standing + 3.8)
                h.threat = max(0.0, h.threat - 10.0)
            elif choice == "event_sponsorship":
                # Respect real available workers & arena capacity; itemized payees
                temp_jobs = min(temp_pool, max(10, budget // 450))
                eff_budget = min(budget, temp_jobs * 450)
                payees: dict[str, int] = {}
                for role_id, pct in (
                    ("commons-guild", 25),       # performers
                    ("hiring-hall", 20),         # riggers
                    ("ceres-vats", 20),          # food
                    ("ring-transit", 12),        # security & crowd move
                    ("clinic-spinning-ward", 11),# medics
                    ("retail-guild", 12),        # cleaning & stalls
                ):
                    e = self.employers.get(role_id)
                    if e and e.status != "failed":
                        got = self._transfer(h.account_id, role_id, (eff_budget * pct) // 100, "house-event")
                        e.revenue_month += got
                        self.v2_cons_month += got
                        payees[role_id] = payees.get(role_id, 0) + got
                        paid_tot += got
                if paid_tot > 0:
                    h.events_sponsored += 1
                    h.standing = min(100.0, h.standing + self.house_event_standing_gain)
                    h.clients = min(600, h.clients + max(2, temp_jobs // 15))
                    h.threat = max(0.0, h.threat - 8.0)
                    reason = "rival standing" if h.standing < peer_st_avg else ("calming unrest" if h.threat > 30.0 else "client patronage")
                    rec = make_event_record(day=self.day, house=h, budget=eff_budget, reason=reason, payees=payees, temp_jobs=temp_jobs, rng=self.rng)
                    self.sponsored_events.append(rec)
                    if len(self.sponsored_events) > 200:
                        del self.sponsored_events[0]
                    self._emit("games", rec["place"], [], list(payees.keys()), f"{h.name} sponsored {rec['kind']} ({paid_tot:,} scrip, {temp_jobs} temp jobs, {reason}).")
            elif choice == "europe_transfer" and europe_open:
                paid_tot = self._transfer(h.account_id, "europe", budget, "house-capital-flight")
                h.europe_assets += paid_tot
                h.standing = max(0.0, h.standing - 1.5)
                h.threat = max(0.0, h.threat - 3.0)
            elif choice == "left_ceres" and europe_open:
                paid_tot = self._transfer(h.account_id, "europe", budget, "house-exit")
                h.europe_assets += paid_tot
                h.exited = True
                h.clients = 0
                h.standing = 0.0
                self._emit("migration", "port-office", [], ["port-office"], f"{h.name} moved {paid_tot:,} scrip to Europe and left Ceres.")

            if paid_tot > 0:
                h.last_spend_month = 0
                h.spend_by_cat[choice] = h.spend_by_cat.get(choice, 0) + paid_tot
            else:
                h.last_spend_month += 1

    def _run_monthly_council_budget(self) -> None:
        """Merchant-republic Council budget policy (rules only, zero model calls).

        Keeps a 3-month operating reserve target. Above that, chooses among tax cuts,
        public hiring/works, repairs, unemployment relief, founding-share grants,
        corporate patronage contracts, and local bank capital support according to who
        holds influence (founding families, proxy companies, and pressure from below).
        """
        council = self.employers["ceres-council"]
        if council.status == "failed":
            return
        sc_cfg = self.cal["sector_contracts"]
        pop = max(1, self.expected_population)
        monthly_air = int(pop * float(self.cal["macro"]["air_tariff_per_resident_day"]["value"]) * 30)
        monthly_ctr = int(pop * (
            float(sc_cfg["education_council_daily_per_res"]["value"])
            + float(sc_cfg["culture_council_daily_per_res"]["value"])
            + float(sc_cfg["comms_council_daily_per_res"]["value"])
            + float(sc_cfg["construction_council_daily_per_res"]["value"])
        ) * 30)
        monthly_ops = council.staff * council.wage * 26 + council.overhead_per_day * 30 + monthly_air + monthly_ctr
        reserve_target = max(150_000_000, monthly_ops * 3)

        # 1. Always repay Council's own debt before distributing surplus
        if council.debt > 0 and council.cash > reserve_target:
            repay = min(council.debt, council.cash - reserve_target)
            if repay > 0:
                self._repay_loan_principal(council.id, council.bank_id, repay)

        # 2. Measure influence from world state
        vt = self.shares.vote_tally()
        tot_sh = max(1, vt["total"])
        if self.is_v2:
            # Checked-out non-serious holders rarely turn out for routine council politics
            ns_dir = vt.get("non_serious_direct", max(0, tot_sh - vt["proxied_total"] - vt["serious_direct"]))
            turnout = 0.20 if (self.air_health >= 90.0 and not self.emergency_levy) else 0.70
            w_fam = (vt["serious_direct"] + turnout * ns_dir) / tot_sh
            w_corp = vt["proxied_total"] / tot_sh + 0.04
        else:
            w_fam = (vt["serious_direct"] + vt.get("non_serious_direct", max(0, tot_sh - vt["proxied_total"] - vt["serious_direct"]))) / tot_sh
            w_corp = vt["proxied_total"] / tot_sh + 0.04
        emp_pop = sum(c.employed for c in self.cohorts.values()) + sum(1 for p in self.people.values() if p.employer)
        unemp_pop = sum(c.count for c in self.cohorts.values() if c.trade == "unemployed")
        unemp_rate = unemp_pop / max(1, emp_pop + unemp_pop)
        med_sav = self._compute_totals()["median_savings"]
        w_below = max(0.0, (unemp_rate - 0.06) * 4.0) + max(0.0, (700 - med_sav) / 900.0)
        # Three separate Council interests: water families, port money, and reactor owners.
        if self.is_v2:
            water_rev = max(1, self.port_state.water_rev_total)
            port_rev = max(1, self.port_state.port_rev_total)
            port_share = port_rev / (water_rev + port_rev)
            if port_share > 0.65 and self.port_state.rival_fuel_pressure > 0.015 and self.goods["propellant"].markup_bps > 1400:
                self.goods["propellant"].markup_bps = max(1200, self.goods["propellant"].markup_bps - 100)
                self._emit(
                    "council", "ceres-council", [], ["occator-refinery", "repair-yard", "hiring-hall"],
                    f"Port firms pressed Occator to trim fuel markup ({self.goods['propellant'].markup_bps/100:.0f}%) after rival fuel pressure reached {self.port_state.rival_fuel_pressure:.2f}.",
                )
            # Reactor owners press for adequate power tariffs; water families push back when power squeezes electrolysis
            pw_emp = self.employers.get("ceres-power")
            pw_g = self.goods.get("power")
            if pw_emp and pw_g:
                if pw_emp.profit_month < 0 and pw_g.markup_bps < 2600:
                    pw_g.markup_bps = min(2600, pw_g.markup_bps + 150)
                    self._emit(
                        "council", "ceres-council", [], ["ceres-power"],
                        f"Reactor owners pressed Council to lift power markup ({pw_g.markup_bps/100:.0f}%) to cover 19.6 GW plant upkeep.",
                    )
                elif pw_g.markup_bps > 2800 and self.employers["occator-refinery"].profit_month < 0:
                    pw_g.markup_bps = max(1800, pw_g.markup_bps - 100)
                    self._emit(
                        "council", "ceres-council", [], ["occator-refinery", "ceres-power"],
                        f"Water families pressed reactor owners to ease power markup ({pw_g.markup_bps/100:.0f}%) to protect fuel margins.",
                    )

        # 3. Deficit response: real bloc-weighted choices (borrow, cut contracts/repairs, or targeted tax)
        if council.cash < (reserve_target * 65) // 100:
            if not self.is_v2:
                if self.tax_rate_income_bps < 2400 or self.tax_rate_profit_bps < 2200:
                    self.tax_rate_income_bps = min(2400, self.tax_rate_income_bps + 50)
                    self.tax_rate_profit_bps = min(2200, self.tax_rate_profit_bps + 50)
                    self.v2_council_decisions += 1
                    self._emit(
                        "council", "ceres-council", [], ["ceres-council"],
                        f"Council raised taxes ({self.tax_rate_income_bps/100:.1f}% income, {self.tax_rate_profit_bps/100:.1f}% profit) with reserve at {council.cash/1e6:.0f}M vs {reserve_target/1e6:.0f}M target.",
                    )
                return

            if w_below >= max(w_fam, w_corp):
                bloc = "pressure from below"
                bc = self.banks["ceres-credit"]
                # Prefer borrowing a bridge or taxing profits instead of hitting workers' wages in a slump
                debt_cap = int(monthly_ops * 3.5)
                if bc.status != "receivership" and bc.car() >= 0.10 and council.debt < debt_cap:
                    need = min(reserve_target - council.cash, debt_cap - council.debt, max(40_000_000, monthly_ops // 2))
                    if need >= 25_000_000 and self._issue_loan(bc.id, council.id, need) == need:
                        self.v2_council_decisions += 1
                        self._emit(
                            "council", "ceres-council", [], ["ceres-council", bc.id],
                            f"Council borrowed {need/1e6:.0f}M from {bc.name} rather than hiking income tax in a slump (driven by {bloc}).",
                        )
                        return
                if self.tax_rate_profit_bps < 2300:
                    self.tax_rate_profit_bps = min(2300, self.tax_rate_profit_bps + 50)
                    self.v2_council_decisions += 1
                    self._emit(
                        "council", "ceres-council", [], ["ceres-council"],
                        f"Council raised profit tax to {self.tax_rate_profit_bps/100:.1f}% while holding income tax at {self.tax_rate_income_bps/100:.1f}% (driven by {bloc}).",
                    )
                    return
            elif w_fam >= w_corp:
                bloc = "founding families"
                # Founding families trim contracts & delay non-air repairs before raising taxes
                if self.council_contract_mult > 0.65:
                    self.council_contract_mult = max(0.65, round(self.council_contract_mult - 0.10, 2))
                    self.v2_council_decisions += 1
                    self._emit(
                        "council", "ceres-council", [], ["ceres-council", "ring-builders", "ceres-academy"],
                        f"Council cut non-air contracts and delayed repairs to {int(self.council_contract_mult * 100)}% to protect reserves (driven by {bloc}).",
                    )
                    return
                if self.tax_rate_income_bps < 2200 or self.tax_rate_profit_bps < 2000:
                    self.tax_rate_income_bps = min(2200, self.tax_rate_income_bps + 25)
                    self.tax_rate_profit_bps = min(2000, self.tax_rate_profit_bps + 50)
                    self.v2_council_decisions += 1
                    self._emit(
                        "council", "ceres-council", [], ["ceres-council"],
                        f"Council raised taxes modestly ({self.tax_rate_income_bps/100:.1f}% income, {self.tax_rate_profit_bps/100:.1f}% profit) after cutting contracts (driven by {bloc}).",
                    )
                    return
            else:
                bloc = "proxy companies"
                # Proxy companies avoid profit-tax hikes: borrow or trim contracts / gently raise income tax
                bu = self.banks["usna-finance"]
                if bu.status != "receivership" and not self.partners["europe"].cut_off and bu.car() >= 0.10 and council.debt < int(monthly_ops * 3.0):
                    need = min(reserve_target - council.cash, max(40_000_000, monthly_ops // 2))
                    if need >= 25_000_000 and self._issue_loan(bu.id, council.id, need) == need:
                        self.v2_council_decisions += 1
                        self._emit(
                            "council", "ceres-council", [], ["ceres-council", bu.id],
                            f"Council borrowed {need/1e6:.0f}M from {bu.name} to shield corporate tax rates (driven by {bloc}).",
                        )
                        return
                if self.tax_rate_income_bps < 2350:
                    self.tax_rate_income_bps = min(2350, self.tax_rate_income_bps + 50)
                    self.v2_council_decisions += 1
                    self._emit(
                        "council", "ceres-council", [], ["ceres-council"],
                        f"Council raised income tax to {self.tax_rate_income_bps/100:.1f}% while holding profit tax at {self.tax_rate_profit_bps/100:.1f}% (driven by {bloc}).",
                    )
                    return
            return

        # Restore delayed contracts gradually when reserves recover above target
        if self.is_v2 and council.cash > reserve_target and self.council_contract_mult < 1.0:
            self.council_contract_mult = min(1.0, round(self.council_contract_mult + 0.05, 2))

        # 4. Surplus allocation when treasury exceeds 115% of reserve
        surplus = council.cash - (reserve_target * 115) // 100
        if surplus < 40_000_000:
            return
        budget = min(surplus, surplus // 2 + 50_000_000)

        # Local bank backstop if Ceres Credit is tight (<11% CAR)
        bc = self.banks["ceres-credit"]
        if bc.status != "receivership" and bc.car() < 0.11 and budget >= 50_000_000:
            inj = min(budget // 2, max(20_000_000, int(bc.loans * 0.12) - bc.equity))
            if inj > 0:
                paid = self._transfer(council.id, bc.id, inj, "council-bank-support")
                if paid > 0:
                    budget -= paid
                    self.v2_council_decisions += 1
                    self._emit(
                        "council", "ceres-council", [], ["ceres-council", "ceres-credit"],
                        f"Council injected {paid/1e6:.0f}M into Ceres Credit Union (CAR {bc.car()*100:.1f}%) to steady local lending.",
                    )

        # Determine dominant bloc for this month's budget choice
        if w_below >= max(w_fam, w_corp):
            bloc = "pressure from below"
            # Cut income tax slowly toward 10% floor when treasury is abundant
            if self.tax_rate_income_bps > 1000 and self.emergency_levy == 0:
                cut = 50 if council.cash > reserve_target * 2 else 25
                self.tax_rate_income_bps = max(1000, self.tax_rate_income_bps - cut)
                self.base_tax_rate_income_bps = min(self.base_tax_rate_income_bps, self.tax_rate_income_bps)
            # Pay unemployment relief directly to seeking non-shareholder cohorts
            unemp_cs = [c for c in self.cohorts.values() if c.trade == "unemployed" and not c.shareholder and c.count > 0]
            if unemp_cs and budget > 0:
                rel_pool = (budget * 45) // 100
                u_tot = sum(c.count for c in unemp_cs)
                paid_rel = 0
                for c in unemp_cs:
                    amt = (rel_pool * c.count) // max(1, u_tot)
                    if amt > 0:
                        paid_rel += self._transfer(council.id, c.account_id, amt, "council-relief")
                budget -= paid_rel
                if paid_rel >= 50_000_000:
                    self.v2_council_decisions += 1
                    self._emit(
                        "council", "ceres-council", [], ["ceres-council"],
                        f"Council cut income tax to {self.tax_rate_income_bps/100:.1f}% and paid {paid_rel/1e6:.0f}M in relief (driven by {bloc}; {unemp_rate*100:.1f}% jobless, median {med_sav:,}).",
                    )
            # Public works & school hiring
            if budget > 0:
                for fid, pct in (("ring-builders", 45), ("ceres-academy", 35), ("commons-guild", 20)):
                    fe = self.employers.get(fid)
                    if fe and fe.status != "failed":
                        got = self._transfer(council.id, fid, (budget * pct) // 100, "council-public-works")
                        fe.revenue_month += got
                        fe.target_staff = min(int(fe.target_staff * 1.015) + 50, int(self.expected_population * 0.08))
                        self.v2_inv_month += (got if fid == "ring-builders" else 0)
        elif w_fam >= w_corp:
            bloc = "founding families"
            # Founding-share civic dividend + repairs contract
            fam_pool = (budget * 55) // 100
            per_sh = fam_pool // tot_sh
            paid_sh = 0
            if per_sh > 0:
                for r in self.shares.ranges:
                    payee = r.proxy if (r.proxy and r.proxy in self.employers and not self.employers[r.proxy].is_bank) else r.holder
                    paid_sh += self._transfer(council.id, payee, r.count * per_sh, "council-share-grant")
            rep_pool = budget - paid_sh
            paid_rep = 0
            for fid, pct in (("repair-yard", 50), ("ring-builders", 35), ("ishaan-air-plant", 15)):
                fe = self.employers.get(fid)
                if fe and fe.status != "failed":
                    got = self._transfer(council.id, fid, (rep_pool * pct) // 100, "council-repairs")
                    fe.revenue_month += got
                    paid_rep += got
                    if fe.equipment_health < 100:
                        fe.equipment_health = min(100, fe.equipment_health + 2)
            if self.tax_rate_income_bps > 1100 and self.emergency_levy == 0:
                self.tax_rate_income_bps = max(1100, self.tax_rate_income_bps - 25)
                self.base_tax_rate_income_bps = min(self.base_tax_rate_income_bps, self.tax_rate_income_bps)
            if paid_sh + paid_rep >= 50_000_000:
                self.v2_council_decisions += 1
                self._emit(
                    "council", "ceres-council", [], ["ceres-council", "repair-yard", "ring-builders"],
                    f"Council distributed {paid_sh/1e6:.0f}M to founding shares and {paid_rep/1e6:.0f}M to repairs (driven by {bloc}).",
                )
        else:
            bloc = "proxy companies"
            # Patronage contracts favor companies holding proxy votes + profit-tax cut
            if self.tax_rate_profit_bps > 850:
                self.tax_rate_profit_bps = max(850, self.tax_rate_profit_bps - 50)
            pat_pool = (budget * 65) // 100
            proxy_cands = ("occator-refinery", "ceres-power", "port-office", "repair-yard", "ring-builders")
            proxy_weights = [
                1 + (self.shares.vote_tally().get("by_proxy", {}).get(fid, 0) // 500)
                for fid in proxy_cands
            ]
            pw_sum = max(1, sum(proxy_weights))
            paid_pat = 0
            for fid, wt in zip(proxy_cands, proxy_weights):
                fe = self.employers.get(fid)
                if fe and fe.status != "failed":
                    got = self._transfer(council.id, fid, (pat_pool * wt) // pw_sum, "council-patronage")
                    fe.revenue_month += got
                    paid_pat += got
            # Small civic dividend with remainder
            rem_pool = budget - paid_pat
            per_sh = rem_pool // tot_sh
            if per_sh > 0:
                for r in self.shares.ranges:
                    payee = r.proxy if (r.proxy and r.proxy in self.employers and not self.employers[r.proxy].is_bank) else r.holder
                    self._transfer(council.id, payee, r.count * per_sh, "council-share-grant")
            if paid_pat >= 50_000_000:
                self.v2_council_decisions += 1
                self._emit(
                    "council", "ceres-council", [], list(proxy_cands),
                    f"Council awarded {paid_pat/1e6:.0f}M in patronage contracts and trimmed profit tax to {self.tax_rate_profit_bps/100:.1f}% (driven by {bloc}).",
                )

    def _route_local_spending(
        self,
        payer_id: str,
        buyer_ring: str,
        budget: int,
        kind: str,
        reason: str,
        fallback_id: str | None = None,
    ) -> int:
        """Route a buyer's EXISTING budget across competing open firms/ventures by price, quality, distance & habit.

        In v2, NO 2.5x incumbent bonus exists and small shops have physical seat/staff/hour
        capacity limits; overflow goes to the matching station-wide sector employer so a
        single 2-staff noodle counter never absorbs a 1.5M-person city's demand.
        """
        if budget <= 0:
            return 0
        cands = [
            e for e in self.employers.values()
            if e.kind == kind and e.status != "failed" and not e.is_bank and (e.staff > 0 or e.owner_id is not None)
        ]
        if not cands:
            return 0
        avg_w = sum(max(1, e.wage) for e in cands) / len(cands)
        buyer_idx = RING_LADDER.index(buyer_ring) if buyer_ring in RING_LADDER else 1
        # Physical daily sales capacity per staff member (seats * turns * hours * modest price)
        cap_per_staff = {
            "food": 160 if self.is_v2 else 240, "bots": 240 if self.is_v2 else 520,
            "courier": 200 if self.is_v2 else 260, "yard": 260 if self.is_v2 else 450,
            "salvage": 300 if self.is_v2 else 600, "claims": 320 if self.is_v2 else 650,
            "shipping": 360 if self.is_v2 else 900, "registry": 260 if self.is_v2 else 450,
        }.get(kind, 220 if self.is_v2 else 350)
        # Matching full-scale v2 sector employer receiving demand above small-shop seat capacity
        sector_overflow = {
            "food": "retail-guild", "bots": "belt-works", "courier": "ring-transit",
            "salvage": "belt-crews", "claims": "claims-houses", "yard": "repair-yard",
        }.get(kind)
        scored: list[tuple[Employer, float]] = []
        for e in cands:
            if self.is_v2 and e.owner_id is not None and e.founded_day >= 0:
                max_day = max(1, e.staff) * cap_per_staff
                sold_today = self.v2_shop_sales_today.get(e.id, 0)
                if sold_today >= max_day:
                    continue
            ering = PLACE_RING.get(e.place, "inner")
            e_idx = RING_LADDER.index(ering) if ering in RING_LADDER else 1
            dist = abs(buyer_idx - e_idx)
            loc_w = 1.0 if dist == 0 else (0.35 if dist == 1 else 0.08)
            owner = self.people.get(e.owner_id) if e.owner_id else None
            skill_lvl = owner.skills.get(e.skill_id, 300) if owner else 380
            quality = max(0.3, skill_lvl / 420.0) * (0.5 + 0.5 * e.equipment_health / 100.0)
            price_f = max(0.55, e.wage / max(1.0, avg_w))
            score = (quality * loc_w) / (price_f ** 1.2)
            if self.is_v2:
                # Gradual customer habit instead of an instant 2.5x incumbent wall
                age_d = max(0, self.day - e.founded_day)
                habit = min(1.35, 1.0 + age_d / 900.0)
                score *= habit
            elif e.founded_day == 0:
                score *= 2.5
            if score > 0.0:
                scored.append((e, score))
        rem = budget
        paid_tot = 0
        if scored:
            scored.sort(key=lambda t: -t[1])
            picked = scored[:8] if self.is_v2 else scored[:6]
            picked_s = sum(sc for _, sc in picked)
            for idx, (e, sc) in enumerate(picked):
                if rem <= 0:
                    break
                share = rem if (not self.is_v2 and idx == len(picked) - 1) else (budget * int(round(sc * 1000 / max(1e-6, picked_s)))) // 1000
                if self.is_v2 and e.owner_id is not None:
                    cap_left = max(0, max(1, e.staff) * cap_per_staff - self.v2_shop_sales_today.get(e.id, 0))
                    share = min(share, cap_left)
                share = min(rem, max(0, share))
                if share > 0:
                    got = self._transfer(payer_id, e.id, share, reason)
                    e.revenue_month += got
                    if self.is_v2:
                        self.v2_shop_sales_today[e.id] = self.v2_shop_sales_today.get(e.id, 0) + got
                    paid_tot += got
                    rem -= got
        if self.is_v2 and rem > 0 and sector_overflow and sector_overflow in self.employers:
            se = self.employers[sector_overflow]
            if se.status != "failed":
                got = self._transfer(payer_id, se.id, rem, reason)
                se.revenue_month += got
                paid_tot += got
        return paid_tot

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

        adv_per_share = max(60, per_share * 10)
        boredom = 0.025 if (self.air_health >= 95.0 and not self.emergency_levy) else 0.005
        debt_pressure = 0.03 if self.banks["ceres-credit"].ldr() > 0.85 else 0.01
        prev_prox = self.shares.vote_tally()["proxied_total"]
        for c in self.cohorts.values():
            if not c.shareholder or c.shares <= 0 or c.serious or c.count <= 0:
                continue
            pc = (c.money + c.deposit) // c.count
            if self.is_v2:
                # Wealthy holders rarely sign away votes for cash, though checked-out heirs still delegate some proxies in quiet times
                adv_ratio = adv_per_share / max(1, pc)
                need_rate = min(0.14, adv_ratio * 0.18) if pc < 6000 else (0.016 + boredom * 0.55)
                rate = need_rate + (debt_pressure if pc < 6000 else 0.0)
            else:
                rate = (0.14 if pc < 450 else 0.05 if pc < 1500 else 0.015) + boredom + debt_pressure
            want = int(c.shares * rate)
            if want <= 0:
                continue
            backer = "america" if (not self.partners["america"].cut_off and not self.partners["europe"].cut_off and self.rng.random() < 0.60) else ref.id
            if backer == ref.id and ref.cash < want * adv_per_share:
                continue
            signed = self.shares.grant_proxy(c.account_id, want, "usna-finance" if backer == "america" else ref.id, self.day + 365)
            if signed > 0:
                self._transfer(backer, c.account_id, signed * adv_per_share, "proxy-advance")

        # Rare direct sale from ruin (when broke and deeply indebted)
        sale_p = max(500, adv_per_share * 3)
        for c in self.cohorts.values():
            if c.shareholder and (c.shares - c.collateral_shares) > 0 and c.count > 0:
                net_pc = (c.money + c.deposit - c.debt - c.europe_debt) // c.count
                if net_pc < -150 and (c.money + c.deposit) // c.count < 250:
                    qty = min(c.shares - c.collateral_shares, self.rng.randint(1, 3))
                    buyer = "america" if (not self.partners["america"].cut_off and not self.partners["europe"].cut_off) else ref.id
                    if buyer == ref.id and ref.cash < qty * sale_p:
                        continue
                    moved = self.shares.transfer_some(c.account_id, "usna-finance" if buyer == "america" else ref.id, qty, clear_proxy=True, new_serious=False)
                    if moved > 0:
                        c.shares -= moved
                        self._transfer(buyer, c.account_id, moved * sale_p, "share-sale")
                        self.shares.sales_from_ruin += moved
                        self._emit("share", "claims-exchange", [], ["usna-finance" if buyer == "america" else ref.id],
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
        if self.is_v2:
            emp_pop = sum(c.employed for c in self.cohorts.values()) + sum(1 for p in self.people.values() if p.employer)
            unemp_rate = unemp_pop / max(1, emp_pop + unemp_pop)
            # In v2, births enter young dependent cohorts and young dependents mature into labor force
            young_dep = [c for c in self.cohorts.values() if c.age_band == "young" and c.trade == "dependent" and not c.shareholder and c.count > 100]
            young_ns = young_dep if young_dep else [c for c in self.cohorts.values() if c.age_band == "young" and not c.shareholder and c.count > 100]
            # ~0.0046/mo of young dependents enter job-seeking (~1/18 yr)
            for dc in young_dep:
                grad = int(dc.count * 0.0046)
                if grad > 0 and dc.count > grad + 50:
                    dst = self._ensure_cohort(dc.ring, "unemployed", "young", dc.means_band, False, bank_id=dc.bank_id)
                    self._move_cohort_people(dc, dst, grad, transfer_shares=False)
        else:
            unemp_rate = unemp_pop / max(1, tot_pop)
            # Births enter NON-shareholder cohorts (each of 60,000 shares passes whole to ONE heir,
            # so shareholder population doesn't silently double from 60k to 120k!)
            young_ns = [c for c in self.cohorts.values() if c.age_band == "young" and not c.shareholder and c.count > 100]
        old = [c for c in self.cohorts.values() if c.age_band == "old" and c.count > 100]
        birth_noise = 0.85 + self.rng.random() * 0.30
        if young_ns:
            per_b = max(1, int(tot_pop * float(self.cal["demographics_and_dynamics"]["birth_rate_monthly"]["value"]) * birth_noise)) // len(young_ns)
            for yc in young_ns:
                yc.count += per_b
                if yc.trade not in ("unemployed", "dependent"):
                    yc.employed += per_b
                self.births_total += per_b
                self.expected_population += per_b
        death_noise = 0.85 + self.rng.random() * 0.30
        if old:
            per_d = max(1, int(tot_pop * float(self.cal["demographics_and_dynamics"]["death_rate_monthly"]["value"]) * death_noise)) // len(old)
            for oc in old:
                if oc.count > per_d + 50:
                    self._apply_cohort_deaths(oc, per_d, from_drugs=False)

        # Real migration responds smoothly to jobs, air, AND real wages vs essentials
        # (no flat 0.0016/mo step function locking every seed into -11..-13% population!)
        fp_now = self.goods["food"].price
        avg_w_day = (self.employers["occator-refinery"].wage + self.employers["ceres-vats"].wage) / 2.0 * (6.0 / 7.0)
        real_surplus = avg_w_day - (fp_now * 2 + self.rent_by_ring["company-decks"] + 3)
        arr_max = float(self.cal["demographics_and_dynamics"]["migration_arr_unemp_max"]["value"])
        dep_min = float(self.cal["demographics_and_dynamics"]["migration_dep_unemp_min"]["value"])
        arr_slope = float(self.cal["demographics_and_dynamics"]["migration_arr_unemp_slope"]["value"])
        dep_slope = float(self.cal["demographics_and_dynamics"]["migration_dep_unemp_slope"]["value"])
        if unemp_rate < arr_max and self.air_health > 85.0 and real_surplus >= 4:
            arr_rate = min(0.0035, max(0.0, (arr_max - unemp_rate) * arr_slope + max(0.0, real_surplus - 4.0) * 0.00010))
            arr = int(tot_pop * arr_rate * (0.70 + self.rng.random() * 0.60))
            if arr > 0:
                dst = self._ensure_cohort("company-decks", "unemployed", "young", "poor", False, bank_id="ceres-credit")
                dst.count += arr
                self.arrivals_total += arr
                self.expected_population += arr
                if self.day % 180 == 0:
                    self._emit("migration", "port-office", [], ["port-office"], f"{arr:,} new workers arrived at Ceres looking for berths.")
        unemp_gap = max(0.0, unemp_rate - dep_min)
        air_gap = max(0.0, (82.0 - self.air_health) / 100.0)
        wage_gap = max(0.0, (3.0 - real_surplus) / 20.0)
        dep_rate = min(0.0045, unemp_gap * dep_slope + air_gap * 0.008 + wage_gap * 0.006)
        if dep_rate > 0.0001:
            dep = max(1, int(tot_pop * dep_rate * (0.70 + self.rng.random() * 0.60)))
            src = next((c for c in self.cohorts.values() if c.trade == "unemployed" and not c.shareholder and c.count > dep + 50), None)
            if src is None:
                src = max((c for c in self.cohorts.values() if not c.shareholder and c.trade != "dependent" and c.count > dep + 100), key=lambda x: x.count, default=None)
            if src:
                if src.employed > 0:
                    src.employed = max(0, src.employed - dep)
                src.count -= dep
                self.departures_total += dep
                self.expected_population -= dep

        # Individual mortality (consistent with cohort aging & drug coverage; notifies every tied person)
        for p in list(self.people.values()):
            if p.age < 55 and not (p.on_drugs and p.drug_coverage < 0.6):
                continue
            base_m = 0.0004 if p.age < 65 else (0.0018 if p.age < 75 else 0.0055)
            if p.on_drugs and p.drug_coverage < 0.6:
                base_m += (0.6 - p.drug_coverage) * 0.003
            if self.rng.random() < base_m:
                self._apply_individual_death(p)

    def _apply_individual_death(self, dead: Person) -> None:
        old_name = dead.name
        old_id = dead.id
        self.deaths_total += 1
        # Transfer estate to a living tied family member when present, else pass to heir keeping slot
        kin = next(
            (self.people.get(str(t[0])) for t in dead.ties if str(t[1]) in _FAMILY_TIE_KINDS and self.people.get(str(t[0])) is not None and str(t[0]) != old_id),
            None,
        )
        if kin is not None and (dead.money + dead.deposit) > 0:
            if dead.deposit > 0:
                dead.money += dead.deposit
                dead.deposit = 0
            estate = dead.money
            self._transfer(old_id, kin.id, estate, "estate-inheritance")
            self._note_choice(kin, f"Inherited {estate:,} scrip from {old_name}.")
        # Notify every living resident tied to the deceased and remove dead tie
        for q in self.people.values():
            if q.id == old_id or not q.ties:
                continue
            for idx_t in range(len(q.ties) - 1, -1, -1):
                if str(q.ties[idx_t][0]) == old_id:
                    tkind = str(q.ties[idx_t][1])
                    q.ties.pop(idx_t)
                    self._note_choice(q, f"Lost {old_name} ({tkind}).")
        # Lease/household passes whole to a young heir (keeps total_population exact with len(people) + cohorts)
        self.births_total += 1
        dead.name = generate_name(self.rng)
        dead.age = self.rng.randint(20, 25)
        dead.health = 92
        dead.sick_days = 0
        dead.missed_meals = 0
        dead.certs = []
        dead.ties = []
        dead.training_skill = None
        dead.training_days_left = 0
        dead.dependents = 0
        self._emit("death", dead.home, [old_id], [], f"{old_name} died; household lease passed to {dead.name}.")

    def _run_yearly_aging_and_inheritance(self) -> None:
        for p in self.people.values():
            p.age += 1
        for c in list(self.cohorts.values()):
            if c.age_band == "old" and c.shares > 0 and c.count > 10:
                inh = max(1, c.shares // 35)
                self.shares.inheritances += inh
                if c.serious:
                    drift = int(inh * (0.45 + self.rng.random() * 0.35))
                    if drift > 0:
                        self.shares.flip_seriousness(c.account_id, drift, to_serious=False)
                else:
                    step = int(inh * (0.05 + self.rng.random() * 0.23))
                    if step > 0:
                        self.shares.flip_seriousness(c.account_id, step, to_serious=True)

    # ------------------------------------------------------------------
    # Labor Market, Dual Insolvency & Vital Monopoly Restructuring
    # ------------------------------------------------------------------
    def _run_labor_market(self) -> None:
        for e in self.employers.values():
            if e.status == "failed" or e.is_bank:
                continue
            payroll_day = e.staff * e.wage
            short_cash = e.cash < payroll_day + e.overhead_per_day
            if short_cash:
                e.loss_days += 1
                e.hours_cut, e.status = True, "strained"
                # Proportional layoffs: a firm with large excess staff cuts in weeks/months, not 1 person/day!
                if e.staff > e.min_staff and e.loss_days >= 3:
                    excess = e.staff - e.min_staff
                    cut_n = max(1, int(excess * 0.18)) if excess >= 20 else max(1, min(excess, excess // 2 + 1))
                    self._lay_off_proportional(e, cut_n)
            else:
                e.loss_days = max(0, e.loss_days - 1)
                e.hours_cut = (payroll_day > 0 and e.cash < payroll_day * 8)
                e.status = "strained" if e.hours_cut else "open"

            # Insolvency tested SEPARATELY from layoffs — regardless of staff level (NO elif!).
            if e.kind != "council":
                debt_insolvent = (
                    e.debt > max(1, e.fixed_capital)
                    and e.profit_month < 0
                    and e.cash < max(e.overhead_per_day * 3, payroll_day * 3)
                )
                if (short_cash and e.loss_days >= int(self.cal["banking"]["vital_insolvency_loss_days"]["value"])) or debt_insolvent or (e.staff == 0 and e.loss_days >= int(self.cal["banking"]["zero_staff_failure_days"]["value"])):
                    if e.vital:
                        self._restructure_vital_firm(e)
                    else:
                        self._fail_employer(e)
                    continue

        open_emps = [
            e for e in self.employers.values()
            if e.status == "open" and not e.is_bank and not e.hours_cut and e.staff < e.target_staff
            and e.cash > max(e.wage * 14, e.staff * e.wage * 10) and (self.day - e.last_layoff_day) >= 14
        ]
        if open_emps:
            open_emps.sort(key=lambda e: e.wage, reverse=True)
            for p in self.people.values():
                if not p.seeking or p.doing == "away" or p.sick_days > 0 or (not self.is_v2 and p.training_days_left > 0):
                    continue
                chosen = open_emps[0]
                if chosen.staff < chosen.target_staff and not (chosen.id == p.last_layoff_emp and (self.day - p.last_layoff_day) < 21):
                    p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = chosen.id, chosen.wage, f"{chosen.name} staff", False, chosen.place
                    chosen.staff += 1
                    self.hires_month += 1
                    self._note_choice(p, f"Hired at {chosen.name} for {chosen.wage} scrip/shift.")

    def _lay_off_proportional(self, e: Employer, count: int) -> int:
        rem = min(count, max(0, e.staff - e.min_staff))
        if rem <= 0:
            return 0
        cut = 0
        # 1. Lay off cohort workers cleanly into unemployed cohorts
        for c in list(self.cohorts.values()):
            if rem <= 0:
                break
            if TRADE_TO_EMPLOYER.get(c.trade) == e.id and c.employed > 0 and c.count > 0:
                take = min(rem, c.employed, c.count)
                if take > 0:
                    dst = self._ensure_cohort(c.ring, "unemployed", c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                    moved = self._move_cohort_people(c, dst, take, transfer_shares=c.shareholder)
                    e.staff = max(0, e.staff - moved)
                    rem -= moved
                    cut += moved
        # 2. Lay off individual staff if more remains (named residents follow the same rules as everyone else)
        if rem > 0:
            for p in self.people.values():
                if rem <= 0:
                    break
                if p.employer == e.id and e.owner_id != p.id:
                    p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = None, 0, None, True, None
                    p.last_layoff_emp, p.last_layoff_day = e.id, self.day
                    e.staff = max(0, e.staff - 1)
                    rem -= 1
                    cut += 1
                    self._note_choice(p, f"Laid off from {e.name} while the firm was short of cash.")
        if cut > 0:
            e.last_layoff_day = self.day
            e.target_staff = max(e.min_staff, min(e.target_staff, e.staff))
            self.layoffs_month += cut
            self.layoffs_total += cut
            if cut >= 500:
                self._emit("layoff", e.place, [], [e.id], f"{e.name} laid off {cut:,} workers while short of cash.")
        return cut

    def _lay_off_one(self, e: Employer) -> None:
        self._lay_off_proportional(e, 1)

    def _restructure_vital_firm(self, e: Employer) -> None:
        e.restructures += 1
        self.restructures_total += 1
        if e.debt > 0:
            # Write down only excess debt above sustainable book solvency (<= 70% of fixed capital)
            # instead of wiping 50% of bank equity every 32 days in a restructuring loop.
            target_debt = int(e.fixed_capital * 0.70)
            wo = max(0, e.debt - target_debt)
            if wo > 0:
                self._write_off_loan(e.id, e.bank_id, min(e.debt, wo))
            elif e.debt > e.staff * e.wage * 60:
                self._write_off_loan(e.id, e.bank_id, min(e.debt, max(1, e.debt // 10)))
        # Raise markups on the restructured firm's own goods so it stops selling below cost
        if self.is_v2:
            firm_goods = {
                "occator-refinery": ("water", "propellant"),
                "ceres-power": ("power",),
                "ceres-vats": ("food",),
                "repair-yard": ("parts",),
            }.get(e.id, ())
            for gid in firm_goods:
                gg = self.goods.get(gid)
                if gg:
                    gg.markup_bps = max(gg.markup_bps + 300, 1800)
        if e.staff > e.min_staff:
            # Restructure cuts excess payroll toward sustainable floor immediately
            self._lay_off_proportional(e, (e.staff - e.min_staff) // 2 + 1)
        recap = max(500_000, e.min_staff * e.wage * 20)
        if not self.partners["america"].cut_off and not self.partners["europe"].cut_off and e.id != "ishaan-air-plant":
            self.owners[e.id] = {"america": 55, "families": 30, "ceres-council": 15}
            self._transfer("america", e.id, recap, "restructure-recap")
        else:
            self.owners[e.id] = {"ceres-council": 65, "families": 35}
            if self.employers["ceres-council"].cash > e.min_staff * e.wage * 10:
                self._transfer("ceres-council", e.id, e.min_staff * e.wage * 10, "restructure-recap")
        # Reset stale monthly loss & loss counter so the same month doesn't re-trigger restructuring every day
        e.loss_days = 0
        e.profit_month = 0
        e.status = "strained"
        e.hours_cut = True
        self._emit("failure", e.place, [], [e.id], f"{e.name} was restructured after insolvency; ownership diluted and debt written down.")

    def _fail_employer(self, e: Employer) -> None:
        if e.debt > 0:
            self._write_off_loan(e.id, e.bank_id, e.debt)
        e.status = "failed"
        for p in self.people.values():
            if p.employer == e.id:
                p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = None, 0, None, True, None
                if e.founded_day > 0 and e.owner_id == p.id:
                    p.last_layoff_emp, p.last_layoff_day = e.id, self.day
                self._note_choice(p, f"Lost work when {e.name} closed after insolvency.")
        for c in list(self.cohorts.values()):
            if TRADE_TO_EMPLOYER.get(c.trade) == e.id and c.count > 0:
                dst = self._ensure_cohort(c.ring, "unemployed", c.age_band, c.means_band, c.shareholder, serious=c.serious, bank_id=c.bank_id)
                self._move_cohort_people(c, dst, c.count, transfer_shares=c.shareholder)
        e.staff = 0
        self.failures_month += 1
        self.failures_total += 1
        if e.founded_day > 0:
            self.ventures_failed_total += 1
            if e.id in self.v2_venture_log:
                self.v2_venture_log[e.id][1] = self.day
        self._emit("failure", e.place, [], [e.id], f"{e.name} closed after insolvency.")

    def _run_monthly_business_dynamics(self) -> None:
        # Demand-, premises-, labor- and credit-gated entry (no hardcoded kind_room ceiling!)
        max_new = max(1, min(4, len(self.people) // 1200 + 1)) if self.is_v2 else max(1, min(6, len(self.people) // 800 + 1))
        opened = 0
        owned_open = {e.owner_id for e in self.employers.values() if e.owner_id and e.status != "failed"}
        ring_pop: dict[str, int] = {}
        unemp_avail = 0
        for c in self.cohorts.values():
            if c.count > 0:
                ring_pop[c.ring] = ring_pop.get(c.ring, 0) + c.count
                if c.trade == "unemployed":
                    unemp_avail += c.count
        for p in self.people.values():
            if opened >= max_new:
                break
            if p.id in owned_open or p.doing == "away" or p.sick_days > 0:
                continue
            # Failed founder takes a 1-year cooldown before risking another startup
            if p.last_layoff_emp and p.last_layoff_emp.startswith("venture-") and (self.day - p.last_layoff_day) < int(self.cal["demographics_and_dynamics"]["founder_cooldown_days"]["value"]):
                continue
            cap = int(self.cal["demographics_and_dynamics"]["founder_startup_capital"]["value"])
            if (p.money + p.deposit) < int(self.cal["demographics_and_dynamics"]["founder_savings_min"]["value"]):
                continue
            best_sid = next((sid for sid, lvl in p.skills.items() if sid in SKILL_TO_VENTURE and lvl >= 380), None)
            if not best_sid:
                continue
            kind, suffix, place, wage, meal = SKILL_TO_VENTURE[best_sid]
            open_same = [e for e in self.employers.values() if e.founded_day > 0 and e.status != "failed" and e.kind == kind]
            existing = len(open_same)
            if self.is_v2:
                # Real limits: premises rent affordability, available workers, bank credit, and live custom/profit
                if unemp_avail < 50:
                    continue
                ring_name = PLACE_RING.get(place, "inner")
                ring_rent_mo = self.rent_by_ring.get(ring_name, 5) * 30
                if (p.money + p.deposit) < cap + ring_rent_mo:
                    continue
                same_in_ring = [e for e in open_same if PLACE_RING.get(e.place, "inner") == ring_name]
                if existing >= 2:
                    # Use median profit (avoids survivor bias from 1-2 booming incumbents!)
                    # and count recent failures in the SAME kind so founders heed local losses.
                    s_profs = sorted(e.profit_month for e in open_same)
                    med_prof = s_profs[len(s_profs) // 2]
                    rs_profs = sorted(e.profit_month for e in same_in_ring) if same_in_ring else s_profs
                    ring_med_prof = rs_profs[len(rs_profs) // 2]
                    recent_fails = sum(
                        1 for vid, (_fd, fail_d) in self.v2_venture_log.items()
                        if fail_d > 0 and self.day - fail_d <= 365 and self.employers.get(vid) and self.employers[vid].kind == kind
                    )
                    if med_prof <= 300 or ring_med_prof <= 0 or recent_fails >= 3:
                        continue
                    crowd_factor = max(0.03, min(1.0, 1.0 / (1.0 + len(same_in_ring) * 0.85 + recent_fails * 0.45)))
                else:
                    crowd_factor = 1.0
            else:
                kind_room = max(2, sum(ring_pop.values()) // 65_000) if kind in ("food", "bots") else max(2, sum(ring_pop.values()) // 220_000)
                if existing >= kind_room:
                    continue
                crowd_factor = 1.0
            bank = self.banks.get(p.bank_id)
            if bank and bank.status == "receivership":
                continue
            chance = (0.20 if self.is_v2 else 0.28) * crowd_factor * (bank.credit_multiplier() if bank else 1.0)
            if self.rng.random() > chance:
                continue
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
                bank_id=p.bank_id, overhead_per_day=28 if self.is_v2 else 20, fixed_capital=30_000,
            )
            self.owners[vid] = {f"person:{p.id}": 100}
            self._transfer(p.id, vid, cap, "business-investment")
            p.employer, p.wage, p.job_title, p.seeking, p.routine.work_place = vid, wage, f"Owner, {vname}", False, place
            owned_open.add(p.id)
            opened += 1
            self.ventures_founded_total += 1
            self.v2_venture_log[vid] = [self.day, 0]
            self._note_choice(p, f"Invested {cap:,} scrip to launch {vname}.")
            self._emit("business", place, [p.id], [vid], f"{p.name} opened {vname} with {cap:,} scrip in startup capital.")

    # ------------------------------------------------------------------
    # Adaptive Cost-Plus Markup Pricing (NO 65% Markup Cap!)
    # ------------------------------------------------------------------
    def _update_prices(self) -> None:
        do_review = (self.day % 7 == 0)
        for gid, g in self.goods.items():
            # Monthly goods (drugs, medicine) only update EWMA on active consumption days
            if gid not in ("drugs", "medicine") or g.used_today > 0:
                g.made_per_day = (g.made_per_day * 6 + g.made_today) // 7
                g.used_per_day = (g.used_per_day * 6 + g.used_today) // 7
            if not do_review:
                continue
            # Imported goods count cargo ALREADY IN TRANSIT toward supply cover using the EXACT SAME
            # share-weighted target_cover_days formula as _run_imports (fixes parts 40->110 ratchet!).
            spec = next(row for row in self.good_specs if row[0] == gid)
            imp_frac, target_cover_days = self._import_cover_params(gid)
            effective_stock = g.stock + (g.in_transit_in if imp_frac > 0 else 0)
            demand_d = max(1, g.used_per_day if g.used_per_day > 0 else g.expected_used_per_day // 2)
            # Match Occator's 90% closed-loop water recovery target (net makeup ~30% of gross throughput)
            if self.is_v2 and gid == "water":
                demand_d = max(1, int(demand_d * 0.30))
            ratio = (effective_stock / demand_d) / max(1, target_cover_days)
            if ratio < 0.85:
                # Raise markup when supply is genuinely short; regulated utility eases hikes once profitable & flush
                step = 120 if ratio < 0.45 else 45
                if self.is_v2 and gid == "power" and g.markup_bps >= 3500:
                    pe = self.employers.get("ceres-power")
                    if pe and pe.cash > pe.staff * pe.wage * 60:
                        step = 10
                g.markup_bps += step
            elif ratio > 1.15:
                g.markup_bps = max(300, g.markup_bps - (140 if ratio > 1.45 else 70))
            elif self.is_v2 and gid == "propellant" and ratio >= 0.90 and self.port_state.rival_fuel_pressure > 0.005:
                # Ships are leaving for the rival fuel stop while tanks are full: trim boom-peak markup!
                g.markup_bps = max(1200, g.markup_bps - 110)
            if g.markup_bps > g.peak_markup_bps:
                g.peak_markup_bps = g.markup_bps
            base_cost = g.unit_cost if g.unit_cost > 0 else g.import_price
            if spec[5] is not None and gid in ("plastics", "metals", "chips", "robots", "drugs", "medicine"):
                # Landed cost includes partner export price + dock-handling tariff actually paid
                landed = self.partners[spec[5]].export_prices.get(gid, g.import_price) + self.dock_import_tariff.get(gid, 0)
                if self.is_v2 and gid in ("chips", "robots"):
                    # Only ~35% of repair-yard handles distribution/integration; the rest does drydock refits
                    yd = self.employers["repair-yard"]
                    yd_u = max(1, self.goods["parts"].expected_used_per_day + self.goods["chips"].expected_used_per_day + self.goods["robots"].expected_used_per_day)
                    yd_add = int((yd.staff * yd.wage + yd.overhead_per_day + yd.depreciation_per_day) * 0.35) // yd_u
                    landed += max(18, yd_add * 2)
                base_cost = max(base_cost, landed)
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
        employed = seeking = 0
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
        for h in self.houses.values():
            if not h.exited:
                buckets.append((h.cash + h.deposit, 1))
        med, top10 = _weighted_median_and_top_share(buckets)
        pop = len(self.people) + sum(c.count for c in self.cohorts.values())
        return {
            "population": pop, "employed": employed, "seeking": seeking,
            "median_savings": med, "top_tenth_share": top10,
            # Net station monetary base (external clearing reserves = net scrip on station;
            # satisfies Δmoney_on_station == Δmoney_in - Δmoney_out exactly under endogenous banking!).
            # Broad money (M2 = all bank deposits) is tracked separately in banks[bid].deposits.
            "money_on_station": self.banks["ceres-credit"].ext_reserves + self.banks["usna-finance"].ext_reserves,
            "money_in": self.money_in, "money_out": self.money_out,
            "loans": self._total_loans(), "defaults": self.defaults_total,
            "air_health": round(self.air_health, 1),
        }

    def _snapshot_month(self) -> None:
        self.monthly_reports.append({
            "day": self.day, "totals": self._compute_totals(),
            "prices": {gid: g.price for gid, g in self.goods.items()},
            "hires": self.hires_month, "layoffs": self.layoffs_month, "quits": self.quits_month,
            "job_switches": self.job_switches_month, "failures": self.failures_month,
            "loans": self.loans_month, "defaults": self.defaults_month,
        })
        self.quits_month = 0
        if self.is_v2:
            # Simple expenditure-based monthly GDP proxy: C + I + (X - M) (computed cleanly from ledger delta)
            cons_m = self.v2_cons_month
            inv_m = self.v2_inv_month
            nx_m = self.v2_exports_month - self.v2_imports_month
            self.v2_monthly_cons.append(cons_m)
            self.v2_monthly_inv.append(inv_m)
            self.v2_monthly_gdp.append(max(0, cons_m + inv_m + nx_m))
            self.v2_cons_month = self.v2_inv_month = self.v2_exports_month = self.v2_imports_month = 0
        self.hires_month = self.layoffs_month = self.job_switches_month = 0
        self.illness_month = self.failures_month = self.loans_month = self.defaults_month = 0
        self.money_in_month = self.money_out_month = 0

    def _snapshot_year(self) -> None:
        sh_pop = sum(c.count for c in self.cohorts.values() if c.shareholder)
        sh_w = sum(c.money + c.deposit for c in self.cohorts.values() if c.shareholder)
        ns_pop = sum(c.count for c in self.cohorts.values() if not c.shareholder)
        ns_w = sum(c.money + c.deposit for c in self.cohorts.values() if not c.shareholder)
        self.yearly_reports.append({
            "year": self.day // 365, "day": self.day, "totals": self._compute_totals(),
            "sh_avg": sh_w // max(1, sh_pop), "ns_avg": ns_w // max(1, ns_pop),
            "bc_car": round(self.banks["ceres-credit"].car(), 3),
            "bu_car": round(self.banks["usna-finance"].car(), 3),
            "bc_loans": self.banks["ceres-credit"].loans,
            "bu_loans": self.banks["usna-finance"].loans,
            "bc_eq": self.banks["ceres-credit"].equity,
            "bu_eq": self.banks["usna-finance"].equity,
            "prices": {gid: g.price for gid, g in self.goods.items()},
            "peak_markups": {gid: round(g.peak_markup_bps / 100.0, 1) for gid, g in self.goods.items()},
            "wages": {eid: self.employers[eid].wage for eid in ("occator-refinery", "ceres-power", "ishaan-air-plant", "ceres-vats", "deck-housing")},
            "votes": self.shares.vote_tally(),
            "wc_active": bool(self.water_contract and self.water_contract.active),
            "partners": {pid: pt.clearing_balance for pid, pt in self.partners.items()},
            "drug_deaths": self.drug_deaths_total,
            "foreclosures": self.foreclosures_to_europe,
            "council_defaults": self.council_defaults_total,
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
        return {
            "schema": 1, "time": self._current_iso(), "seed": self.seed,
            "places": [{"id": pl.id, "name": pl.name, "ring": pl.ring, "kind": pl.kind, "people": counts[pl.id], "open": self._is_place_open(pl.id, mod, dow)} for pl in self.places.values()],
            "people": people_rows,
            "employers": [{"id": e.id, "name": e.name, "place": e.place, "staff": e.staff, "openings": max(0, e.target_staff - e.staff), "wage": e.wage, "cash": e.cash, "status": e.status} for e in self.employers.values()],
            "ships": [{"id": sh.id, "name": sh.name, "state": sh.state, "place": sh.berth, "departs": _format_iso(self.start_dt + timedelta(minutes=sh.next_depart_min)) if sh.state == "docked" else None, "arrives": _format_iso(self.start_dt + timedelta(minutes=sh.arrive_min)) if sh.arrive_min else None, "crew": list(sh.crew_ids)} for sh in self.ships.values()],
            "goods": [{"id": g.id, "name": g.name, "stock": g.stock, "unit": g.unit, "price": g.price, "made_per_day": g.made_per_day, "used_per_day": g.used_per_day} for g in self.goods.values()],
            "totals": self._compute_totals(),
            "cost": {"sim_minutes": self.sim_minutes, "cpu_seconds": round(self._elapsed_cpu_so_far(), 4), "events": self.total_events, "state_bytes": self.estimate_state_bytes(), "model_calls": 0},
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
            "ambition": p.ambition, "skills": dict(p.skills),
            "ties": [{"to": t[0], "kind": t[1], "trust": t[2]} for t in p.ties],
            "seeking": p.seeking, "rent_arrears": p.rent_arrears, "credit_score": p.credit_score,
            "owns_bot": p.owns_bot, "bot_payments_left": p.bot_payments_left,
            "debt": p.debt, "bank_id": p.bank_id, "drug_coverage": round(p.drug_coverage, 3),
            "recent_choices": [{"day": int(d), "reason": str(r)} for d, r in p.choices],
        }

    def events_since(self, seq: int, limit: int = 200) -> list[dict[str, Any]]:
        return [ev for ev in self.events if ev["seq"] > seq][:limit]

    # ------------------------------------------------------------------
    # Save & Load (Exact Schema v6 Round-Trip)
    # ------------------------------------------------------------------
    def estimate_state_bytes(self) -> int:
        return len(json.dumps(self.to_dict(), separators=(",", ":")).encode("utf-8"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": 6, "seed": self.seed, "start_iso": _format_iso(self.start_dt),
            "calibration_path": self.calibration_path,
            "sim_minutes": self.sim_minutes, "day": self.day,
            "rng_state": json.loads(json.dumps(self.rng.getstate())),
            "event_seq": self.event_seq, "total_events": self.total_events, "events": list(self.events),
            "initial_rext": self.initial_rext, "initial_deposits": self.initial_deposits, "initial_loans": self.initial_loans,
            "money_in": self.money_in, "money_out": self.money_out,
            "money_in_month": self.money_in_month, "money_out_month": self.money_out_month,
            "credit_created_total": self.credit_created_total, "credit_repaid_total": self.credit_repaid_total,
            "ledger_by_reason": self.ledger_by_reason,
            "water_export_margin_month": self.water_export_margin_month,
            "last_water_royalty_per_share": self.last_water_royalty_per_share,
            "usna_finance_start_share": self.usna_finance_start_share,
            "europe_share_loans_issued": self.europe_share_loans_issued,
            "foreclosures_to_europe": self.foreclosures_to_europe,
            "total_population": self.total_population, "expected_population": self.expected_population,
            "births_total": self.births_total, "deaths_total": self.deaths_total, "drug_deaths_total": self.drug_deaths_total,
            "arrivals_total": self.arrivals_total, "departures_total": self.departures_total,
            "remote_share_holders": self.remote_share_holders,
            "air_health": self.air_health, "emergency_levy": self.emergency_levy,
            "council_defaults_total": self.council_defaults_total,
            "tax_rate_income_bps": self.tax_rate_income_bps, "tax_rate_profit_bps": self.tax_rate_profit_bps,
            "renew_water_agreement": self.renew_water_agreement, "belt_demand_wave": self.belt_demand_wave,
            "next_venture_id": self.next_venture_id, "next_cargo_id": self.next_cargo_id,
            "ship_delay_days_total": self.ship_delay_days_total,
            "ice_pause_range": list(self.ice_pause_range) if self.ice_pause_range else None,
            "half_power_range": list(self.half_power_range) if self.half_power_range else None,
            "cut_off_america_day": self.cut_off_america_day, "cut_off_europe_day": self.cut_off_europe_day,
            "cut_off_mars_day": self.cut_off_mars_day, "cut_off_belt_day": self.cut_off_belt_day,
            "scale": self.scale, "defaults_total": self.defaults_total, "loans_issued_total": self.loans_issued_total,
            "failures_total": self.failures_total, "restructures_total": self.restructures_total,
            "layoffs_total": self.layoffs_total, "quits_total": self.quits_total, "ventures_founded_total": self.ventures_founded_total,
            "ventures_failed_total": self.ventures_failed_total,
            "hh_cargo_day": self.hh_cargo_day, "hh_cargo_ewma": self.hh_cargo_ewma,
            "hh_cargo_revenue_month": self.hh_cargo_revenue_month,
            "drug_shortage_months": self.drug_shortage_months,
            "water_contract": asdict(self.water_contract) if self.water_contract else None,
            "banks": {k: v.to_dict() for k, v in self.banks.items()},
            "partners": {k: v.to_dict() for k, v in self.partners.items()},
            "cargo_in_transit": [c.to_dict() for c in self.cargo_in_transit],
            "goods": {k: asdict(v) for k, v in self.goods.items()},
            "employers": {k: asdict(v) for k, v in self.employers.items()},
            "owners": self.owners,
            "ships": {k: asdict(v) for k, v in self.ships.items()},
            "cohorts": {k: [
                c.id, c.ring, c.trade, c.age_band, c.means_band, c.shareholder,
                c.count, c.employed, c.money, c.deposit, c.shares, c.serious,
                c.proxied_shares, c.proxy_company, c.rent_per_day, c.wage_per_day,
                c.bank_id, c.debt, c.drug_coverage, c.on_drugs, c.credit_score,
                c.missed_debt_months, c.default_cooldown_months,
                c.europe_debt, c.collateral_shares, c.europe_missed_months,
            ] for k, c in self.cohorts.items()},
            "people": {k: {
                **{f: getattr(v, f) for f in (
                    "id", "name", "age", "written", "home", "place", "to", "depart_min", "arrive_min",
                    "doing", "employer", "money", "deposit", "skills", "ties", "ambition", "health",
                    "fed_today", "seeking", "job_title", "wage", "ship_id", "sick_days", "missed_meals",
                    "unemployed_days", "bot_payments_left", "owns_bot", "training_skill", "training_days_left",
                    "rent_arrears", "credit_score", "last_layoff_emp", "last_layoff_day",
                    "goal_peak_savings", "goal_missed_logged", "bank_id", "debt", "drug_coverage", "on_drugs",
                    "certs", "missed_debt_months", "dependents", "choices_total", "choices",
                )},
                "routine": asdict(v.routine),
            } for k, v in self.people.items()},
            "shares": self.shares.to_dict(),
            "v2_trailing_cost_day": dict(self.v2_trailing_cost_day),
            "v2_cons_month": self.v2_cons_month,
            "v2_inv_month": self.v2_inv_month,
            "v2_exports_month": self.v2_exports_month,
            "v2_imports_month": self.v2_imports_month,
            "v2_monthly_gdp": list(self.v2_monthly_gdp),
            "v2_monthly_inv": list(self.v2_monthly_inv),
            "v2_monthly_cons": list(self.v2_monthly_cons),
            "v2_venture_log": {k: list(v) for k, v in self.v2_venture_log.items()},
            "v2_power_contract_price": self.v2_power_contract_price,
            "v2_power_contract_renew_day": self.v2_power_contract_renew_day,
            "v2_council_decisions": self.v2_council_decisions,
            "council_contract_mult": self.council_contract_mult,
            "houses": {k: v.to_dict() for k, v in self.houses.items()},
            "house_pressures": dict(self.house_pressures),
            "sponsored_events": list(self.sponsored_events),
            "port_state": self.port_state.to_dict(),
        }

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), separators=(",", ":")), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "Simulation":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        sim = cls(seed=int(data["seed"]), start_iso=str(data["start_iso"]), calibration=data.get("calibration_path"))
        rs = data["rng_state"]
        sim.rng.setstate((rs[0], tuple(rs[1]), rs[2]))
        for field_name in (
            "sim_minutes", "day", "event_seq", "total_events",
            "initial_rext", "initial_deposits", "initial_loans",
            "money_in", "money_out", "money_in_month", "money_out_month",
            "credit_created_total", "credit_repaid_total",
            "water_export_margin_month", "last_water_royalty_per_share", "usna_finance_start_share",
            "europe_share_loans_issued", "foreclosures_to_europe",
            "total_population", "expected_population", "births_total", "deaths_total", "drug_deaths_total",
            "arrivals_total", "departures_total", "remote_share_holders",
            "air_health", "emergency_levy", "council_defaults_total",
            "tax_rate_income_bps", "tax_rate_profit_bps", "renew_water_agreement",
            "belt_demand_wave", "next_venture_id", "next_cargo_id",
            "ship_delay_days_total", "cut_off_america_day", "cut_off_europe_day",
            "cut_off_mars_day", "cut_off_belt_day",
            "scale", "defaults_total", "loans_issued_total", "failures_total", "restructures_total",
            "layoffs_total", "ventures_founded_total", "ventures_failed_total",
            "hh_cargo_day", "hh_cargo_ewma", "hh_cargo_revenue_month",
            "drug_shortage_months",
        ):
            setattr(sim, field_name, data[field_name])
        sim.events = deque(data["events"], maxlen=EVENT_HISTORY_LIMIT)
        sim.ledger_by_reason = dict(data["ledger_by_reason"])
        sim.ice_pause_range = tuple(data["ice_pause_range"]) if data["ice_pause_range"] else None
        sim.half_power_range = tuple(data["half_power_range"]) if data["half_power_range"] else None
        sim.water_contract = WaterContract(**data["water_contract"]) if data["water_contract"] else None
        for pdef in sim.content.places.values():
            sim.places[pdef.id] = Place(
                id=pdef.id, name=pdef.name, ring=pdef.ring, kind=pdef.kind,
                open_days=pdef.open_days, open_from=pdef.open_from, open_to=pdef.open_to,
                rent_per_day=sim.rent_by_place.get(pdef.id, 0),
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
            kw.setdefault("certs", [])
            kw.setdefault("missed_debt_months", 0)
            kw.setdefault("dependents", 0)
            kw.setdefault("choices_total", len(kw.get("choices", [])))
            sim.people[k] = Person(**kw, routine=rt)
        sim.shares = ShareRegistry.from_dict(data["shares"])
        sim.v2_trailing_cost_day = {k: int(v) for k, v in data.get("v2_trailing_cost_day", {}).items()}
        sim.v2_cons_month = int(data.get("v2_cons_month", 0))
        sim.v2_inv_month = int(data.get("v2_inv_month", 0))
        sim.v2_exports_month = int(data.get("v2_exports_month", 0))
        sim.v2_imports_month = int(data.get("v2_imports_month", 0))
        sim.v2_monthly_gdp = list(data.get("v2_monthly_gdp", []))
        sim.v2_monthly_inv = list(data.get("v2_monthly_inv", []))
        sim.v2_monthly_cons = list(data.get("v2_monthly_cons", []))
        sim.quits_total = int(data.get("quits_total", 0))
        sim.v2_venture_log = {k: list(v) for k, v in data.get("v2_venture_log", {}).items()}
        sim.v2_power_contract_price = int(data.get("v2_power_contract_price", 5))
        sim.v2_power_contract_renew_day = int(data.get("v2_power_contract_renew_day", 180))
        sim.v2_council_decisions = int(data.get("v2_council_decisions", 0))
        sim.council_contract_mult = float(data.get("council_contract_mult", 1.0))
        sim.houses = {k: House.from_dict(v) for k, v in data.get("houses", {}).items()}
        sim.house_pressures = dict(data.get("house_pressures", default_pressure_flags()))
        sim.sponsored_events = list(data.get("sponsored_events", []))
        sim.port_state = PortTrafficState.from_dict(data["port_state"]) if "port_state" in data else PortTrafficState()
        sim._pick_tracked_residents()
        return sim
