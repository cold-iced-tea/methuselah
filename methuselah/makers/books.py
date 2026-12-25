"""Firm books, Wright's Law learning curve, capacity construction, and strict reconciliation."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from .catalog_specs import ALL_CATEGORIES, SKILLS


def learning_multiplier(cumulative_units: int, progress_ratio: float = 0.85, floor: float = 0.40) -> float:
    """Wright's Law build-hour multiplier: each doubling scales hours by progress_ratio."""
    n = max(1, int(cumulative_units))
    pr = max(0.65, min(0.99, float(progress_ratio)))
    return max(floor, min(1.0, n ** math.log2(pr)))


@dataclass
class ConstructionProject:
    start_year: int
    complete_year: int
    category: str
    added_units: int
    total_capex: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_year": self.start_year,
            "complete_year": self.complete_year,
            "category": self.category,
            "added_units": self.added_units,
            "total_capex": self.total_capex,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ConstructionProject":
        return cls(
            start_year=int(data["start_year"]),
            complete_year=int(data["complete_year"]),
            category=str(data["category"]),
            added_units=int(data["added_units"]),
            total_capex=float(data["total_capex"]),
        )


@dataclass
class PlantLine:
    category: str
    annual_units: int
    book_value: float
    age_years: int = 0
    under_construction: list[ConstructionProject] = field(default_factory=list)

    def overhead_cost(self) -> float:
        """Annual fixed plant overhead (~6% of replacement capex + depreciation proxy)."""
        spec = ALL_CATEGORIES[self.category]
        replacement = self.annual_units * spec.capex_per_annual_unit
        return round(0.05 * replacement, 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "annual_units": self.annual_units,
            "book_value": round(self.book_value, 2),
            "age_years": self.age_years,
            "under_construction": [p.to_dict() for p in self.under_construction],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PlantLine":
        return cls(
            category=str(data["category"]),
            annual_units=int(data["annual_units"]),
            book_value=float(data["book_value"]),
            age_years=int(data.get("age_years", 0)),
            under_construction=[ConstructionProject.from_dict(p) for p in data.get("under_construction", ())],
        )


@dataclass
class PatentRecord:
    patent_id: str
    part_id: str
    category: str
    owner: str
    filed_year: int
    expires_year: int
    mode: str  # "proprietary" | "licensable" | "open"
    royalty_rate: float = 0.0
    upfront_fee: float = 0.0
    licensees: dict[str, float] = field(default_factory=dict)  # licensee_firm_id -> royalty_rate
    expired: bool = False

    def is_copyable(self, year: int) -> bool:
        return self.expired or year >= self.expires_year or self.mode == "open"

    def to_dict(self) -> dict[str, Any]:
        return {
            "patent_id": self.patent_id,
            "part_id": self.part_id,
            "category": self.category,
            "owner": self.owner,
            "filed_year": self.filed_year,
            "expires_year": self.expires_year,
            "mode": self.mode,
            "royalty_rate": self.royalty_rate,
            "upfront_fee": self.upfront_fee,
            "licensees": dict(self.licensees),
            "expired": self.expired,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PatentRecord":
        return cls(
            patent_id=str(data["patent_id"]),
            part_id=str(data["part_id"]),
            category=str(data["category"]),
            owner=str(data["owner"]),
            filed_year=int(data["filed_year"]),
            expires_year=int(data["expires_year"]),
            mode=str(data["mode"]),
            royalty_rate=float(data.get("royalty_rate", 0.0)),
            upfront_fee=float(data.get("upfront_fee", 0.0)),
            licensees={str(k): float(v) for k, v in data.get("licensees", {}).items()},
            expired=bool(data.get("expired", False)),
        )


@dataclass
class InstalledCohort:
    """Group of identical parts installed in a given year at a place."""

    cohort_id: str
    place_id: str
    buyer_id: str
    buyer_bloc: str
    part_id: str
    category: str
    maker: str
    place_made: str
    install_year: int
    initial_units: int
    active_units: int
    retired_units: int = 0
    destroyed_units: int = 0
    cumulative_failures: int = 0
    fittings: dict[str, str] = field(default_factory=dict)

    def age(self, current_year: int) -> int:
        return max(0, current_year - self.install_year)

    def reconcile(self) -> bool:
        return self.initial_units == self.active_units + self.retired_units + self.destroyed_units

    def to_dict(self) -> dict[str, Any]:
        return {
            "cohort_id": self.cohort_id,
            "place_id": self.place_id,
            "buyer_id": self.buyer_id,
            "buyer_bloc": self.buyer_bloc,
            "part_id": self.part_id,
            "category": self.category,
            "maker": self.maker,
            "place_made": self.place_made,
            "install_year": self.install_year,
            "initial_units": self.initial_units,
            "active_units": self.active_units,
            "retired_units": self.retired_units,
            "destroyed_units": self.destroyed_units,
            "cumulative_failures": self.cumulative_failures,
            "fittings": dict(self.fittings),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "InstalledCohort":
        return cls(
            cohort_id=str(data["cohort_id"]),
            place_id=str(data["place_id"]),
            buyer_id=str(data["buyer_id"]),
            buyer_bloc=str(data["buyer_bloc"]),
            part_id=str(data["part_id"]),
            category=str(data["category"]),
            maker=str(data["maker"]),
            place_made=str(data["place_made"]),
            install_year=int(data["install_year"]),
            initial_units=int(data["initial_units"]),
            active_units=int(data["active_units"]),
            retired_units=int(data.get("retired_units", 0)),
            destroyed_units=int(data.get("destroyed_units", 0)),
            cumulative_failures=int(data.get("cumulative_failures", 0)),
            fittings={str(k): str(v) for k, v in data.get("fittings", {}).items()},
        )


@dataclass
class FirmYearFlow:
    """Explicit annual flow ledger so every credit, kilogram, and unit reconciles."""

    year: int
    cash_start: float = 0.0
    # Inflows
    revenue_primary: float = 0.0
    revenue_spares: float = 0.0
    revenue_royalties: float = 0.0
    revenue_licence_upfront: float = 0.0
    loan_draws: float = 0.0
    asset_sale_proceeds: float = 0.0
    # Outflows
    material_purchases: float = 0.0
    component_purchases: float = 0.0
    payroll: float = 0.0
    hiring_severance: float = 0.0
    plant_capex: float = 0.0
    plant_overhead: float = 0.0
    rd_spend: float = 0.0
    royalty_payments: float = 0.0
    licence_upfront_paid: float = 0.0
    debt_principal_repaid: float = 0.0
    interest_paid: float = 0.0
    recall_warranty_costs: float = 0.0
    acquisition_paid: float = 0.0
    cash_end: float = 0.0

    # Material flows (kg)
    materials_start: dict[str, float] = field(default_factory=dict)
    materials_bought: dict[str, float] = field(default_factory=dict)
    materials_consumed: dict[str, float] = field(default_factory=dict)
    materials_end: dict[str, float] = field(default_factory=dict)

    # Unit flows (count by part_id)
    units_start: dict[str, int] = field(default_factory=dict)
    units_produced: dict[str, int] = field(default_factory=dict)
    units_bought: dict[str, int] = field(default_factory=dict)
    units_sold_primary: dict[str, int] = field(default_factory=dict)
    units_sold_spares: dict[str, int] = field(default_factory=dict)
    units_consumed_bom: dict[str, int] = field(default_factory=dict)
    units_scrapped: dict[str, int] = field(default_factory=dict)
    units_end: dict[str, int] = field(default_factory=dict)

    def total_inflows(self) -> float:
        return (
            self.revenue_primary
            + self.revenue_spares
            + self.revenue_royalties
            + self.revenue_licence_upfront
            + self.loan_draws
            + self.asset_sale_proceeds
        )

    def total_outflows(self) -> float:
        return (
            self.material_purchases
            + self.component_purchases
            + self.payroll
            + self.hiring_severance
            + self.plant_capex
            + self.plant_overhead
            + self.rd_spend
            + self.royalty_payments
            + self.licence_upfront_paid
            + self.debt_principal_repaid
            + self.interest_paid
            + self.recall_warranty_costs
            + self.acquisition_paid
        )

    def net_operating_profit(self) -> float:
        rev = self.revenue_primary + self.revenue_spares + self.revenue_royalties + self.revenue_licence_upfront
        opex = (
            self.material_purchases
            + self.component_purchases
            + self.payroll
            + self.hiring_severance
            + self.plant_overhead
            + self.rd_spend
            + self.royalty_payments
            + self.licence_upfront_paid
            + self.interest_paid
            + self.recall_warranty_costs
        )
        return rev - opex

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "year": self.year,
            "cash_start": round(self.cash_start, 2),
            "revenue_primary": round(self.revenue_primary, 2),
            "revenue_spares": round(self.revenue_spares, 2),
            "revenue_royalties": round(self.revenue_royalties, 2),
            "material_purchases": round(self.material_purchases, 2),
            "component_purchases": round(self.component_purchases, 2),
            "payroll": round(self.payroll, 2),
            "plant_capex": round(self.plant_capex, 2),
            "plant_overhead": round(self.plant_overhead, 2),
            "rd_spend": round(self.rd_spend, 2),
            "interest_paid": round(self.interest_paid, 2),
            "recall_warranty_costs": round(self.recall_warranty_costs, 2),
            "net_operating_profit": round(self.net_operating_profit(), 2),
            "cash_end": round(self.cash_end, 2),
        }


@dataclass
class FirmBooks:
    """Complete private financial, physical, and IP ledger for one firm."""

    firm_id: str
    home_place: str
    bloc: str
    cash: float
    debt: float = 0.0
    interest_rate: float = 0.06
    alive: bool = True
    closed_year: int | None = None
    closed_reason: str | None = None
    acquired_by: str | None = None
    default_count: int = 0
    plant: dict[str, PlantLine] = field(default_factory=dict)
    workers: dict[str, int] = field(default_factory=dict)
    skills: dict[str, float] = field(default_factory=dict)
    stock_materials: dict[str, float] = field(default_factory=dict)
    stock_parts: dict[str, int] = field(default_factory=dict)
    cumulative_volume_by_part: dict[str, int] = field(default_factory=dict)
    cumulative_volume_by_category: dict[str, int] = field(default_factory=dict)
    credit_months_offered: int = 0
    rd_spend_by_skill: dict[str, float] = field(default_factory=dict)
    private_feedback: list[dict[str, Any]] = field(default_factory=list)
    yearly_summaries: list[dict[str, Any]] = field(default_factory=list)
    current_flow: FirmYearFlow | None = None

    def __post_init__(self) -> None:
        for sk in SKILLS:
            self.workers.setdefault(sk, 5)
            self.skills.setdefault(sk, 1.0)

    def plant_book_value(self) -> float:
        return sum(p.book_value for p in self.plant.values()) + sum(
            proj.total_capex for p in self.plant.values() for proj in p.under_construction
        )

    def equity(self) -> float:
        return self.cash + self.plant_book_value() - self.debt

    def credit_limit(self) -> float:
        """Maximum total debt allowed: tied to plant assets and working equity, reduced after defaults."""
        if not self.alive:
            return 0.0
        base = max(500_000.0, 0.85 * self.plant_book_value() + 0.50 * max(0.0, self.cash))
        if self.default_count > 0:
            base *= max(0.25, 1.0 - 0.35 * self.default_count)
        return round(base, 2)

    def available_annual_capacity(self, category: str) -> int:
        line = self.plant.get(category)
        return line.annual_units if line is not None else 0

    def begin_year(self, year: int) -> FirmYearFlow:
        flow = FirmYearFlow(
            year=year,
            cash_start=self.cash,
            materials_start=dict(self.stock_materials),
            units_start=dict(self.stock_parts),
        )
        self.current_flow = flow
        return flow

    def finish_year(self) -> FirmYearFlow:
        assert self.current_flow is not None
        flow = self.current_flow
        flow.cash_end = self.cash
        flow.materials_end = dict(self.stock_materials)
        flow.units_end = dict(self.stock_parts)
        self.yearly_summaries.append(flow.to_summary_dict())
        return flow

    def record_cash_in(self, field_name: str, amount: float) -> None:
        assert amount >= -1e-9, f"Negative cash inflow {amount} for {field_name}"
        if amount == 0:
            return
        self.cash += amount
        if self.current_flow is not None:
            setattr(self.current_flow, field_name, getattr(self.current_flow, field_name) + amount)

    def record_cash_out(self, field_name: str, amount: float) -> None:
        assert amount >= -1e-9, f"Negative cash outflow {amount} for {field_name}"
        if amount == 0:
            return
        self.cash -= amount
        if self.current_flow is not None:
            setattr(self.current_flow, field_name, getattr(self.current_flow, field_name) + amount)

    def add_material(self, material: str, kg: float) -> None:
        assert kg >= 0
        self.stock_materials[material] = self.stock_materials.get(material, 0.0) + kg
        if self.current_flow is not None:
            self.current_flow.materials_bought[material] = self.current_flow.materials_bought.get(material, 0.0) + kg

    def consume_material(self, material: str, kg: float) -> None:
        assert kg >= 0
        have = self.stock_materials.get(material, 0.0)
        if have + 1e-6 < kg:
            raise ValueError(f"{self.firm_id} insufficient material '{material}': have {have:.4f}, need {kg:.4f}")
        self.stock_materials[material] = max(0.0, have - kg)
        if self.current_flow is not None:
            self.current_flow.materials_consumed[material] = self.current_flow.materials_consumed.get(material, 0.0) + kg

    def add_units(self, part_id: str, qty: int, *, bought: bool = False) -> None:
        assert qty >= 0
        if qty == 0:
            return
        self.stock_parts[part_id] = self.stock_parts.get(part_id, 0) + qty
        if self.current_flow is not None:
            bucket = self.current_flow.units_bought if bought else self.current_flow.units_produced
            bucket[part_id] = bucket.get(part_id, 0) + qty

    def remove_units(self, part_id: str, qty: int, *, reason: str) -> None:
        """reason in {'sold_primary', 'sold_spares', 'consumed_bom', 'scrapped'}."""
        assert qty >= 0
        if qty == 0:
            return
        have = self.stock_parts.get(part_id, 0)
        if have < qty:
            raise ValueError(f"{self.firm_id} insufficient stock of '{part_id}': have {have}, need {qty}")
        self.stock_parts[part_id] = have - qty
        if self.current_flow is not None:
            attr = f"units_{reason}"
            bucket = getattr(self.current_flow, attr)
            bucket[part_id] = bucket.get(part_id, 0) + qty

    def to_private_snapshot(self) -> dict[str, Any]:
        """Full private books snapshot for THIS firm only (never exposed to rivals)."""
        return {
            "firm_id": self.firm_id,
            "home_place": self.home_place,
            "bloc": self.bloc,
            "alive": self.alive,
            "cash": round(self.cash, 2),
            "debt": round(self.debt, 2),
            "equity": round(self.equity(), 2),
            "credit_limit": round(self.credit_limit(), 2),
            "interest_rate": self.interest_rate,
            "default_count": self.default_count,
            "plant": {k: v.to_dict() for k, v in sorted(self.plant.items())},
            "workers": dict(sorted(self.workers.items())),
            "skills": {k: round(v, 3) for k, v in sorted(self.skills.items())},
            "stock_materials": {k: round(v, 2) for k, v in sorted(self.stock_materials.items()) if v > 0},
            "stock_parts": {k: v for k, v in sorted(self.stock_parts.items()) if v > 0},
            "cumulative_volume_by_part": dict(sorted(self.cumulative_volume_by_part.items())),
            "credit_months_offered": self.credit_months_offered,
        }


def reconcile_firm_year(firm: FirmBooks, *, tol: float = 1e-4) -> list[str]:
    """Check strict cash, material, and unit conservation for a firm's latest year."""
    issues: list[str] = []
    flow = firm.current_flow
    if flow is None:
        return ["no_flow_recorded"]

    expected_cash = flow.cash_start + flow.total_inflows() - flow.total_outflows()
    if abs(expected_cash - flow.cash_end) > tol:
        issues.append(
            f"{firm.firm_id} year {flow.year} cash mismatch: "
            f"expected={expected_cash:.4f}, actual={flow.cash_end:.4f}"
        )

    all_mats = (
        set(flow.materials_start)
        | set(flow.materials_bought)
        | set(flow.materials_consumed)
        | set(flow.materials_end)
    )
    for m in sorted(all_mats):
        s = flow.materials_start.get(m, 0.0)
        b = flow.materials_bought.get(m, 0.0)
        c = flow.materials_consumed.get(m, 0.0)
        e = flow.materials_end.get(m, 0.0)
        if e < -tol:
            issues.append(f"{firm.firm_id} year {flow.year} negative material '{m}': {e:.4f}")
        if abs((s + b - c) - e) > tol:
            issues.append(
                f"{firm.firm_id} year {flow.year} material '{m}' mismatch: "
                f"{s:.4f}+{b:.4f}-{c:.4f} != {e:.4f}"
            )

    all_parts = (
        set(flow.units_start)
        | set(flow.units_produced)
        | set(flow.units_bought)
        | set(flow.units_sold_primary)
        | set(flow.units_sold_spares)
        | set(flow.units_consumed_bom)
        | set(flow.units_scrapped)
        | set(flow.units_end)
    )
    for pid in sorted(all_parts):
        s = flow.units_start.get(pid, 0)
        p = flow.units_produced.get(pid, 0)
        b = flow.units_bought.get(pid, 0)
        sp = flow.units_sold_primary.get(pid, 0)
        ss = flow.units_sold_spares.get(pid, 0)
        cb = flow.units_consumed_bom.get(pid, 0)
        sc = flow.units_scrapped.get(pid, 0)
        e = flow.units_end.get(pid, 0)
        if e < 0:
            issues.append(f"{firm.firm_id} year {flow.year} negative unit stock '{pid}': {e}")
        if (s + p + b - sp - ss - cb - sc) != e:
            issues.append(
                f"{firm.firm_id} year {flow.year} unit '{pid}' mismatch: "
                f"{s}+{p}+{b}-{sp}-{ss}-{cb}-{sc} != {e}"
            )

    return issues


def reconcile_world_year(
    firms: dict[str, FirmBooks],
    cohorts: list[InstalledCohort],
    *,
    tol: float = 1e-4,
) -> list[str]:
    """Check reconciliation across every firm and every installed cohort."""
    issues: list[str] = []
    for firm in firms.values():
        if firm.current_flow is not None:
            issues.extend(reconcile_firm_year(firm, tol=tol))
    for cohort in cohorts:
        if not cohort.reconcile():
            issues.append(
                f"cohort {cohort.cohort_id} unit mismatch: "
                f"initial={cohort.initial_units} != active={cohort.active_units} + "
                f"retired={cohort.retired_units} + destroyed={cohort.destroyed_units}"
            )
    return issues
