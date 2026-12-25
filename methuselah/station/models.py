"""Core state dataclasses for Stage 1 Ceres station core (stdlib only)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class ReactorPark:
    """One 4-GW multi-unit nuclear park (EPA Table 16: ~1,974 FTEs/park)."""

    id: str
    capacity_mw: int             # 4,000 MW -> 96,000 MWh/day
    broken_until_day: int = -1   # -1 means operational; >= current day means offline
    fault_reason: str = ""

    def is_online(self, day: int) -> bool:
        return self.broken_until_day < 0 or day >= self.broken_until_day

    def daily_capacity_mwh(self, day: int) -> int:
        return self.capacity_mw * 24 if self.is_online(day) else 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ReactorPark":
        return cls(**data)


@dataclass(slots=True)
class PowerPolicy:
    """Explicit, visible curtailment and priority policy (Rule 4)."""

    authority: str = "ceres-council"
    priority_order: tuple[str, ...] = ("air", "heat")
    base_tariff: int = 11
    history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "authority": self.authority,
            "priority_order": list(self.priority_order),
            "base_tariff": self.base_tariff,
            "history": list(self.history),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PowerPolicy":
        return cls(
            authority=str(data["authority"]),
            priority_order=tuple(data["priority_order"]),
            base_tariff=int(data["base_tariff"]),
            history=list(data["history"]),
        )


@dataclass(slots=True)
class PowerBid:
    """One bid in the daily spare-power auction (shared by people and companies)."""

    seq: int
    bidder_id: str
    qty_mwh: int
    max_price: int
    on_credit: bool = False
    purpose: str = "general"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Firm:
    """One enterprise or civic authority in the Stage 1 chain."""

    id: str
    name: str
    kind: str                       # utility | industrial | port | housing | civic | placeholder
    staff: int
    target_staff: int
    min_staff: int
    wage: int                       # scrip/worker/day
    stocks: dict[str, int] = field(default_factory=dict)
    inv_cost: dict[str, int] = field(default_factory=dict)  # total book cost of held stocks for exact COGS
    output_good: str | None = None
    price: int = 0
    base_price: int = 0
    unit_cost: int = 0
    target_days: int = 14
    min_restart_stock: int = 0      # prevents zero-sales restart trap (Rule 5 / Astra #3)
    demand_ma: int = 0              # EMA of orders_received (including refused/short-filled!)
    orders_received_today: int = 0
    orders_delivered_today: int = 0
    orders_refused_today: int = 0
    is_placeholder: bool = False    # True ONLY for belt-workshop-placeholder (never resizes!)

    # Accrual P&L for current 30-day month (kept intact through reserve check! Astra #5)
    revenue_month: int = 0
    cogs_month: int = 0
    expense_month: int = 0          # payroll + non-COGS operating costs
    interest_month: int = 0
    bad_debt_month: int = 0
    trailing_daily_cost: int = 0    # updated at month close BEFORE clearing monthly counters
    last_month_net_profit: int = 0
    dividends_paid_total: int = 0
    tax_paid_total: int = 0
    power_bid_banned_until: int = -1
    unpaid_wage_days: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "staff": self.staff,
            "target_staff": self.target_staff,
            "min_staff": self.min_staff,
            "wage": self.wage,
            "stocks": dict(self.stocks),
            "inv_cost": dict(self.inv_cost),
            "output_good": self.output_good,
            "price": self.price,
            "base_price": self.base_price,
            "unit_cost": self.unit_cost,
            "target_days": self.target_days,
            "min_restart_stock": self.min_restart_stock,
            "demand_ma": self.demand_ma,
            "orders_received_today": self.orders_received_today,
            "orders_delivered_today": self.orders_delivered_today,
            "orders_refused_today": self.orders_refused_today,
            "is_placeholder": self.is_placeholder,
            "revenue_month": self.revenue_month,
            "cogs_month": self.cogs_month,
            "expense_month": self.expense_month,
            "interest_month": self.interest_month,
            "bad_debt_month": self.bad_debt_month,
            "trailing_daily_cost": self.trailing_daily_cost,
            "last_month_net_profit": self.last_month_net_profit,
            "dividends_paid_total": self.dividends_paid_total,
            "tax_paid_total": self.tax_paid_total,
            "power_bid_banned_until": self.power_bid_banned_until,
            "unpaid_wage_days": self.unpaid_wage_days,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Firm":
        d = dict(data)
        d["stocks"] = {k: int(v) for k, v in d["stocks"].items()}
        d["inv_cost"] = {k: int(v) for k, v in d["inv_cost"].items()}
        return cls(**d)


@dataclass(slots=True)
class ResidentUnit:
    """Unified resident unit used for BOTH aggregate groups (count=N) and named people (count=1).

    Because groups and named people share the exact same class and daily step,
    they live under identical wages, taxes, dependent sharing, food, rent,
    health, strike, and power-bidding rules (eliminating Astra Finding #8).
    """

    id: str                         # "group:..." or "person:..."
    name: str
    is_named: bool
    role: str                       # worker | unemployed | dependent
    ring: str                       # company-decks | inner | middle | outer
    employer_id: str | None         # firm id if role == "worker", else None
    count: int                      # 1 for named people, N for aggregate groups
    age: int = 30
    health: int = 950               # 0..1000 (95.0%)
    hunger_days: int = 0
    air_stress: int = 0             # 0..1000
    cold_stress: int = 0            # 0..1000
    on_strike: bool = False
    strike_days: int = 0
    missed_meals_total: int = 0
    power_bid_banned_until: int = -1
    bought_spare_power_mwh: int = 0
    deaths_total: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ResidentUnit":
        return cls(**data)


@dataclass(slots=True)
class CargoManifest:
    """In-transit off-station import with realistic voyage travel time."""

    id: int
    partner_id: str
    buyer_id: str
    good_id: str
    qty: int
    unit_price: int
    depart_day: int
    arrive_day: int
    voyage_kind: str                # freight | fast | belt_local
    status: str = "in_transit"      # in_transit | arrived | refused

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CargoManifest":
        return cls(**data)


@dataclass(slots=True)
class AtmosphereState:
    """Physical station atmosphere and habitat thermal status."""

    co2_ppm: int = 2_000
    o2_kpa_x100: int = 2_130        # 21.30 kPa (integer hundredths for determinism)
    air_quality: int = 1_000        # 0..1000
    heat_coverage_bps: int = 10_000 # 0..10000 basis points (100.00%)
    o2_coverage_bps: int = 10_000
    scrub_coverage_bps: int = 10_000
    food_coverage_bps: int = 10_000

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AtmosphereState":
        return cls(**data)


@dataclass(slots=True)
class ProductionRecord:
    """Audit record of one executed recipe batch run on a given day."""

    recipe_id: str
    producer: str
    batches: int
    output_good: str
    output_qty: int
    inputs_used: dict[str, int]
    power_mwh: int
    shifts_used: int
    waste_heat_mwh: int = 0
    bottleneck: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
