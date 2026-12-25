"""Stock-Flow Consistent (SFC) banking, 5-partner trade, and goods-in-transit core.

Design sources (see docs/economy.md, docs/history.md, docs/economy-design.md):
- Caiani et al. (2016), JEDC 69: endogenous bank money (loans create deposits,
  repayments destroy them, defaults write down bank equity), capital-adequacy
  (CAR) credit rationing so banks can lose money and still lend, adaptive
  cost-plus markup pricing (no artificial 65% markup cap).
- Poledna et al. (2023), EER 151: small-open-economy closure, dual insolvency
  (illiquid + negative equity), stock-flow calibrated sector accounts.
- 2180 partner split (owner decision, 2026-12-24):
  * America (`america`): makes & sells long-life drugs (crazy prices!), chips,
    and ships; buys Ceres water (including 2151-2181 Water Agreement).
  * Europe (`europe`): the solar system's bank — credit, clearing, insurance;
    makes nothing. Funds part of `usna-finance`'s 30% Ceres branch via an
    interbank credit line, and lends directly to founding-shareholder families
    against physical founding share certificates as collateral.
  * Rest of Earth (`earth_rest`): Japan robots, China heavy goods; buys metals.
  * Mars (`mars`): food, plastics, bulk manufactures; buys propellant.
  * Metal Belt (`belt`): metals, structural parts; buys water, food, crews.

Every quantity and scrip amount is an exact Python integer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .calibration import subval, val

# 11 Goods: (id, name, unit, base_price, target_days, partner, voy_lo, voy_hi, import_price)
GOOD_SPECS: tuple[tuple[str, str, str, int, int, str | None, int, int, int], ...] = (
    ("water",      "Water",             "t",     subval("goods", "water", "base_price"),      subval("goods", "water", "target_days"),      None,         0,   0, subval("goods", "water", "import_price")),
    ("propellant", "Propellant",        "t",     subval("goods", "propellant", "base_price"), subval("goods", "propellant", "target_days"), None,         0,   0, subval("goods", "propellant", "import_price")),
    ("power",      "Power",             "unit",  subval("goods", "power", "base_price"),      subval("goods", "power", "target_days"),      None,         0,   0, subval("goods", "power", "import_price")),
    ("food",       "Food",              "meal",  subval("goods", "food", "base_price"),       subval("goods", "food", "target_days"),       "mars",      75, 105, subval("goods", "food", "import_price")),
    ("plastics",   "Plastics & Bulk",   "unit",  subval("goods", "plastics", "base_price"),   subval("goods", "plastics", "target_days"),   "mars",      75, 105, subval("goods", "plastics", "import_price")),
    ("metals",     "Structural Metals", "unit",  subval("goods", "metals", "base_price"),     subval("goods", "metals", "target_days"),     "belt",      35,  65, subval("goods", "metals", "import_price")),
    ("parts",      "Parts",             "unit",  subval("goods", "parts", "base_price"),      subval("goods", "parts", "target_days"),      "belt",      35,  65, subval("goods", "parts", "import_price")),
    ("chips",      "American Chips",    "unit",  subval("goods", "chips", "base_price"),      subval("goods", "chips", "target_days"),      "america",  120, 160, subval("goods", "chips", "import_price")),
    ("robots",     "Robots & Heavy",    "unit",  subval("goods", "robots", "base_price"),     subval("goods", "robots", "target_days"),     "earth_rest",120,160, subval("goods", "robots", "import_price")),
    ("drugs",      "Long-Life Drugs",   "dose",  subval("goods", "drugs", "base_price"),      subval("goods", "drugs", "target_days"),      "america",  110, 150, subval("goods", "drugs", "import_price")),
    ("medicine",   "Basic Medicine",    "dose",  subval("goods", "medicine", "base_price"),   subval("goods", "medicine", "target_days"),   "europe",   110, 145, subval("goods", "medicine", "import_price")),
)

GOOD_SPEC_MAP = {row[0]: row for row in GOOD_SPECS}

# Vital monopolies that restructure (ownership dilutes) instead of vanishing.
# repair-yard MUST be vital: it fabricates parts & handles chips/robots imports for the whole station.
VITAL_FIRMS = frozenset({
    "occator-refinery", "ceres-power", "ishaan-air-plant",
    "ceres-credit", "repair-yard", "ceres-vats", "clinic-spinning-ward",
    "hiring-hall",
})

# Unnamed bulk tanker fleets carrying ~319M t/yr of Ceres water/propellant exports (separate from the 6 named ships)
BULK_FLEET_INIT: dict[str, dict[str, int]] = {
    "america": {"hulls": 806, "hull_capacity_t": 100_000, "round_trip_days": 294},
    "mars":    {"hulls": 738, "hull_capacity_t":  80_000, "round_trip_days": 194},
    "belt":    {"hulls": 563, "hull_capacity_t":  60_000, "round_trip_days": 114},
}


@dataclass(slots=True)
class BankState:
    """Real double-entry balance sheet for a Ceres bank (endogenous money)."""

    id: str                      # "ceres-credit" or "usna-finance"
    name: str
    deposits: int                # liability: sum of all checking + savings held here
    loans: int                   # asset: sum of all domestic loans owed to this bank
    ext_reserves: int            # asset: external clearing reserves / nostro claims
    fixed_capital: int           # asset: vaults, terminals, buildings
    europe_credit_line: int      # liability: funding borrowed from European banks (primarily usna-finance!)
    equity: int                  # capital: fixed_capital + loans + ext_reserves - deposits - europe_credit_line
    apr_loan_bps: int = val("banking", "apr_loan_bps")      # 8.50% base loan APR
    apr_deposit_bps: int = val("banking", "apr_deposit_bps")   # 2.00% base deposit APR
    fee_bps: int = val("banking", "fee_bps")            # 0.40% clearing/banking fee
    status: str = "open"         # open|stressed|receivership
    writeoffs_total: int = 0
    writeoffs_year: int = 0
    interest_income_total: int = 0
    interest_paid_total: int = 0
    fee_income_total: int = 0
    loans_issued_total: int = 0
    loans_repaid_total: int = 0
    defaults_count: int = 0
    recaps_total: int = 0
    failures_total: int = 0
    owners: dict[str, int] = field(default_factory=dict)
    in_receivership_days: int = 0

    def car(self) -> float:
        if self.loans <= 0:
            return 1.0 if self.equity >= 0 else 0.0
        return self.equity / self.loans

    def ldr(self) -> float:
        if self.deposits <= 0:
            return 0.0
        return self.loans / self.deposits

    def lcr(self) -> float:
        if self.deposits <= 0:
            return 1.0
        return self.ext_reserves / self.deposits

    def check_balance(self) -> None:
        expected_eq = self.fixed_capital + self.loans + self.ext_reserves - self.deposits - self.europe_credit_line
        if expected_eq != self.equity:
            raise AssertionError(
                f"Bank {self.id} BS broken: K({self.fixed_capital})+L({self.loans})+R({self.ext_reserves})"
                f"-D({self.deposits})-EU({self.europe_credit_line})={expected_eq} != equity({self.equity})"
            )

    def credit_multiplier(self) -> float:
        if self.status == "receivership":
            return 0.0
        c = self.car()
        if c >= 0.12:
            return 1.0
        if c >= 0.08:
            return 0.45 + 0.55 * ((c - 0.08) / 0.04)
        if c >= 0.02:
            return 0.10 + 0.35 * ((c - 0.02) / 0.06)
        return 0.0

    def update_rates_and_status(self, default_rate_annual: float) -> bool:
        entered_rec = False
        c = self.car()
        risk_spread = int(min(450, max(0, default_rate_annual * 3000)))
        if c < 0.02:
            if self.status != "receivership":
                entered_rec = True
                self.failures_total += 1
            self.status = "receivership"
            car_spread = 450
            self.in_receivership_days += 1
        elif c < 0.08:
            self.status = "stressed"
            car_spread = int((0.08 - c) / 0.06 * 350) + 100
            self.in_receivership_days = 0
        else:
            self.status = "open"
            car_spread = 0
            self.in_receivership_days = 0
        self.apr_loan_bps = max(550, min(1800, 850 + risk_spread + car_spread))
        self.apr_deposit_bps = max(50, min(400, min(200, self.apr_loan_bps - 500)))
        return entered_rec

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name,
            "deposits": self.deposits, "loans": self.loans,
            "ext_reserves": self.ext_reserves, "fixed_capital": self.fixed_capital,
            "europe_credit_line": self.europe_credit_line,
            "equity": self.equity, "apr_loan_bps": self.apr_loan_bps,
            "apr_deposit_bps": self.apr_deposit_bps, "fee_bps": self.fee_bps,
            "status": self.status, "writeoffs_total": self.writeoffs_total,
            "writeoffs_year": self.writeoffs_year,
            "interest_income_total": self.interest_income_total,
            "interest_paid_total": self.interest_paid_total,
            "fee_income_total": self.fee_income_total,
            "loans_issued_total": self.loans_issued_total,
            "loans_repaid_total": self.loans_repaid_total,
            "defaults_count": self.defaults_count,
            "recaps_total": self.recaps_total,
            "failures_total": self.failures_total,
            "owners": dict(self.owners),
            "in_receivership_days": self.in_receivership_days,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BankState":
        return cls(**data)


def build_good_specs(cal: dict[str, Any] | None = None) -> tuple[tuple[str, str, str, int, int, str | None, int, int, int], ...]:
    if cal is None:
        return GOOD_SPECS
    g = cal["goods"]
    return (
        ("water",      "Water",             "t",     int(g["water"]["base_price"]["value"]),      int(g["water"]["target_days"]["value"]),      None,          0,   0, int(g["water"]["import_price"]["value"])),
        ("propellant", "Propellant",        "t",     int(g["propellant"]["base_price"]["value"]), int(g["propellant"]["target_days"]["value"]), None,          0,   0, int(g["propellant"]["import_price"]["value"])),
        ("power",      "Power",             "unit",  int(g["power"]["base_price"]["value"]),      int(g["power"]["target_days"]["value"]),      None,          0,   0, int(g["power"]["import_price"]["value"])),
        ("food",       "Food",              "meal",  int(g["food"]["base_price"]["value"]),       int(g["food"]["target_days"]["value"]),       "mars",       75, 105, int(g["food"]["import_price"]["value"])),
        ("plastics",   "Plastics & Bulk",   "unit",  int(g["plastics"]["base_price"]["value"]),   int(g["plastics"]["target_days"]["value"]),   "mars",       75, 105, int(g["plastics"]["import_price"]["value"])),
        ("metals",     "Structural Metals", "unit",  int(g["metals"]["base_price"]["value"]),     int(g["metals"]["target_days"]["value"]),     "belt",       35,  65, int(g["metals"]["import_price"]["value"])),
        ("parts",      "Parts",             "unit",  int(g["parts"]["base_price"]["value"]),      int(g["parts"]["target_days"]["value"]),      "belt",       35,  65, int(g["parts"]["import_price"]["value"])),
        ("chips",      "American Chips",    "unit",  int(g["chips"]["base_price"]["value"]),      int(g["chips"]["target_days"]["value"]),      "america",   120, 160, int(g["chips"]["import_price"]["value"])),
        ("robots",     "Robots & Heavy",    "unit",  int(g["robots"]["base_price"]["value"]),     int(g["robots"]["target_days"]["value"]),     "earth_rest",120, 160, int(g["robots"]["import_price"]["value"])),
        ("drugs",      "Long-Life Drugs",   "dose",  int(g["drugs"]["base_price"]["value"]),      int(g["drugs"]["target_days"]["value"]),      "america",   110, 150, int(g["drugs"]["import_price"]["value"])),
        ("medicine",   "Basic Medicine",    "dose",  int(g["medicine"]["base_price"]["value"]),   int(g["medicine"]["target_days"]["value"]),   "europe",    110, 145, int(g["medicine"]["import_price"]["value"])),
    )


@dataclass(slots=True)
class PartnerState:
    """Aggregate off-station trading partner (totals only, never populations)."""

    id: str                           # "america", "europe", "earth_rest", "mars", "belt"
    name: str
    clearing_balance: int             # sum(all partners' clearing_balance) == -sum(banks.ext_reserves)
    trade_credit_net: int             # unpaid cargo invoices
    credit_limit: int                 # negative limit before credit tightening / default
    light_minutes: int                # one-way light-time for public quotes (step size is 1 day)
    cut_off: bool = False
    cut_off_day: int | None = None
    export_prices: dict[str, int] = field(default_factory=dict)
    import_ceilings: dict[str, int] = field(default_factory=dict)
    demand_daily: dict[str, int] = field(default_factory=dict)
    supply_cap_daily: dict[str, int] = field(default_factory=dict)
    # Partner-to-partner multilateral clearing (daily base flow with America/Rest-of-Earth via Europe)
    earth_trade_daily: int = 0
    # Unnamed bulk tanker fleet metrics
    bulk_hulls: int = 0
    bulk_capacity_t: int = 0
    bulk_round_trip_days: int = 0
    bulk_tonnes_shipped: int = 0
    # Tracking
    exports_to_partner_total: int = 0
    imports_from_partner_total: int = 0
    refusals_total: int = 0
    defaults_total: int = 0
    defaulted_scrip_total: int = 0
    crew_charter_daily: int = 0

    def credit_tightness(self) -> float:
        if self.cut_off:
            return 0.0
        if self.clearing_balance >= -self.credit_limit // 2:
            return 1.0
        if self.clearing_balance >= -self.credit_limit:
            span = max(1, self.credit_limit // 2)
            over = (-self.clearing_balance) - (self.credit_limit // 2)
            return max(0.35, 1.0 - 0.65 * (over / span))
        return 0.25

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name,
            "clearing_balance": self.clearing_balance,
            "trade_credit_net": self.trade_credit_net,
            "credit_limit": self.credit_limit,
            "light_minutes": self.light_minutes,
            "cut_off": self.cut_off, "cut_off_day": self.cut_off_day,
            "export_prices": dict(self.export_prices),
            "import_ceilings": dict(self.import_ceilings),
            "demand_daily": dict(self.demand_daily),
            "supply_cap_daily": dict(self.supply_cap_daily),
            "earth_trade_daily": self.earth_trade_daily,
            "bulk_hulls": self.bulk_hulls,
            "bulk_capacity_t": self.bulk_capacity_t,
            "bulk_round_trip_days": self.bulk_round_trip_days,
            "bulk_tonnes_shipped": self.bulk_tonnes_shipped,
            "exports_to_partner_total": self.exports_to_partner_total,
            "imports_from_partner_total": self.imports_from_partner_total,
            "refusals_total": self.refusals_total,
            "defaults_total": self.defaults_total,
            "defaulted_scrip_total": self.defaulted_scrip_total,
            "crew_charter_daily": self.crew_charter_daily,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PartnerState":
        d = dict(data)
        d.setdefault("crew_charter_daily", 0)
        return cls(**d)


@dataclass(slots=True)
class CargoInTransit:
    """Physical cargo manifest with exact value, voyage time, and partial settlement."""

    id: int
    partner: str          # "america" | "earth_rest" | "mars" | "belt"
    direction: str        # "import" | "export"
    good: str
    qty: int
    unit_price: int
    contract_value: int
    paid_on_dispatch: int
    depart_day: int
    arrive_day: int
    firm_id: str
    is_treaty: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "partner": self.partner, "direction": self.direction,
            "good": self.good, "qty": self.qty, "unit_price": self.unit_price,
            "contract_value": self.contract_value, "paid_on_dispatch": self.paid_on_dispatch,
            "depart_day": self.depart_day, "arrive_day": self.arrive_day,
            "firm_id": self.firm_id, "is_treaty": self.is_treaty,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CargoInTransit":
        return cls(**data)


def init_banks(
    dep_by_bank: dict[str, int],
    loan_by_bank: dict[str, int],
    cal: dict[str, Any] | None = None,
) -> dict[str, BankState]:
    """Initialize Ceres Credit Union (70%) and USNA Finance (30%, partly funded by Europe).

    Exact identity per bank:
        equity == fixed_capital + loans + ext_reserves - deposits - europe_credit_line
    """
    dep_c = dep_by_bank["ceres-credit"]
    dep_u = dep_by_bank["usna-finance"]
    loan_c = loan_by_bank["ceres-credit"]
    loan_u = loan_by_bank["usna-finance"]

    def _bv(key: str) -> int:
        return int(cal["banking"][key]["value"]) if cal is not None else int(val("banking", key))

    # USNA Finance funds ~22% of its lending via a European interbank credit line!
    eu_line_u = (loan_u * _bv("europe_credit_line_share_bps")) // 1000
    rext_c = (dep_c * _bv("rext_share_ceres_credit_bps")) // 1000
    rext_u = (dep_u * _bv("rext_share_usna_bps")) // 1000 + eu_line_u
    k_c = max(5_000, (dep_c * _bv("bank_k_ceres_credit_bps")) // 1000)
    k_u = max(2_500, (dep_u * _bv("bank_k_usna_bps")) // 1000)
    eq_c = k_c + loan_c + rext_c - dep_c
    eq_u = k_u + loan_u + rext_u - dep_u - eu_line_u

    bc = BankState(
        id="ceres-credit", name="Ceres Credit Union",
        deposits=dep_c, loans=loan_c, ext_reserves=rext_c,
        fixed_capital=k_c, europe_credit_line=0, equity=eq_c,
        apr_loan_bps=_bv("apr_loan_bps"), apr_deposit_bps=_bv("apr_deposit_bps"), fee_bps=_bv("fee_bps"),
        owners={"families": 100},
    )
    bu = BankState(
        id="usna-finance", name="USNA Finance Branch",
        deposits=dep_u, loans=loan_u, ext_reserves=rext_u,
        fixed_capital=k_u, europe_credit_line=eu_line_u, equity=eq_u,
        apr_loan_bps=_bv("apr_loan_bps"), apr_deposit_bps=_bv("apr_deposit_bps"), fee_bps=_bv("fee_bps"),
        owners={"america": 100},
    )
    bc.check_balance()
    bu.check_balance()
    return {"ceres-credit": bc, "usna-finance": bu}


def init_partners(
    rext_total: int,
    eu_credit_line_total: int,
    cal: dict[str, Any] | None = None,
    scale_override: float | None = None,
) -> dict[str, PartnerState]:
    """Initialize all 5 partners as a closed multilateral clearing system.

    Exact clearing invariant at t=0:
        sum(p.clearing_balance) == -rext_total
    Note: Europe holds `eu_credit_line_total` as an asset against USNA Finance,
    offset inside Europe's net clearing position.
    """
    def _pv(pid: str, key: str) -> int:
        if cal is not None:
            return int(cal["partners"][pid][key]["value"])
        return int(subval("partners", pid, key))

    def _gv(gid: str, key: str) -> int:
        if cal is not None:
            return int(cal["goods"][gid][key]["value"])
        return int(subval("goods", gid, key))

    def _cc(pid: str) -> int:
        if cal is not None and "crew_charter_daily" in cal["partners"][pid]:
            return int(cal["partners"][pid]["crew_charter_daily"]["value"])
        return 0

    is_v2 = cal is not None and int(cal.get("schema", 1)) >= 2
    if scale_override is not None:
        scale = max(0.0003, float(scale_override))
    else:
        scale = max(0.0003, rext_total / 2_125_000_000.0) if rext_total > 0 else 1.0
    m_bal = -(rext_total * 200) // 1000
    b_bal = -(rext_total * 160) // 1000
    er_bal = -(rext_total * 120) // 1000
    am_bal = -(rext_total * 260) // 1000
    eu_bal = -rext_total - m_bal - b_bal - er_bal - am_bal

    america = PartnerState(
        id="america", name="United States of North America",
        clearing_balance=am_bal,
        trade_credit_net=0,
        credit_limit=max(10_000_000, int(_pv("america", "credit_limit_15m") * scale)),
        light_minutes=_pv("america", "light_minutes"),
        export_prices={"chips": _gv("chips", "import_price"), "drugs": _gv("drugs", "import_price")},
        import_ceilings={"water": 32 if is_v2 else 40, "propellant": 78 if is_v2 else 50},
        demand_daily={"water": max(0, int(_pv("america", "demand_water_daily") * scale))},
        supply_cap_daily={"chips": max(1, int(55_000 * scale)), "drugs": max(1, int(80_000 * scale))},
        earth_trade_daily=0,
        bulk_hulls=BULK_FLEET_INIT["america"]["hulls"],
        bulk_capacity_t=BULK_FLEET_INIT["america"]["hull_capacity_t"],
        bulk_round_trip_days=BULK_FLEET_INIT["america"]["round_trip_days"],
        crew_charter_daily=int(_cc("america") * scale) if _cc("america") > 0 else 0,
    )
    europe = PartnerState(
        id="europe", name="European Banking Clearinghouse",
        clearing_balance=eu_bal,
        trade_credit_net=eu_credit_line_total,  # USNA Finance credit line asset held by Europe
        credit_limit=max(10_000_000, int(_pv("europe", "credit_limit_15m") * scale)),
        light_minutes=_pv("europe", "light_minutes"),
        # Europe: credit, clearing, insurance + basic medicine & cheap long-proven parts (little labor, high margin)
        export_prices={"medicine": _gv("medicine", "import_price"), "parts": 34},
        import_ceilings={},
        demand_daily={},
        supply_cap_daily={"medicine": max(1, int(90_000 * scale)), "parts": max(1, int(35_000 * scale))},
        earth_trade_daily=0,
    )
    earth_rest = PartnerState(
        id="earth_rest", name="Rest of Earth (Japan / China)",
        clearing_balance=er_bal,
        trade_credit_net=0,
        credit_limit=max(10_000_000, int(_pv("earth_rest", "credit_limit_15m") * scale)),
        light_minutes=_pv("earth_rest", "light_minutes"),
        export_prices={"robots": _gv("robots", "import_price")},
        import_ceilings={"metals": 48 if is_v2 else 50},
        demand_daily={"metals": max(0, int(_pv("earth_rest", "demand_metals_daily") * scale))},
        supply_cap_daily={"robots": max(1, int(45_000 * scale))},
        earth_trade_daily=0,
        crew_charter_daily=int(_cc("earth_rest") * scale) if _cc("earth_rest") > 0 else 0,
    )
    mars = PartnerState(
        id="mars", name="Mars Settlements & Depots",
        clearing_balance=m_bal,
        trade_credit_net=0,
        credit_limit=max(5_000_000, int(_pv("mars", "credit_limit_15m") * scale)),
        light_minutes=_pv("mars", "light_minutes"),
        export_prices={"food": _gv("food", "import_price"), "plastics": _gv("plastics", "import_price")},
        import_ceilings={"propellant": 78 if is_v2 else 54, "water": 32 if is_v2 else 36},
        demand_daily={"propellant": max(0, int(_pv("mars", "demand_propellant_daily") * scale))},
        supply_cap_daily={"food": max(1, int(1_100_000 * scale)), "plastics": max(1, int(210_000 * scale))},
        earth_trade_daily=int(_pv("mars", "earth_trade_daily") * scale),  # signed: <0 means Mars buys from America/Belt
        bulk_hulls=BULK_FLEET_INIT["mars"]["hulls"],
        bulk_capacity_t=BULK_FLEET_INIT["mars"]["hull_capacity_t"],
        bulk_round_trip_days=BULK_FLEET_INIT["mars"]["round_trip_days"],
        crew_charter_daily=int(_cc("mars") * scale) if _cc("mars") > 0 else 0,
    )
    belt = PartnerState(
        id="belt", name="Metal Belt Mining World",
        clearing_balance=b_bal,
        trade_credit_net=0,
        credit_limit=max(5_000_000, int(_pv("belt", "credit_limit_15m") * scale)),
        light_minutes=_pv("belt", "light_minutes"),
        export_prices={"metals": _gv("metals", "import_price"), "parts": _gv("parts", "import_price")},
        import_ceilings={"water": 32 if is_v2 else 40, "food": 9 if is_v2 else 11, "propellant": 78 if is_v2 else 50},
        demand_daily={"water": max(0, int(_pv("belt", "demand_water_daily") * scale))},
        supply_cap_daily={"metals": max(1, int(125_000 * scale)), "parts": max(1, int(65_000 * scale))},
        earth_trade_daily=int(_pv("belt", "earth_trade_daily") * scale),
        bulk_hulls=BULK_FLEET_INIT["belt"]["hulls"],
        bulk_capacity_t=BULK_FLEET_INIT["belt"]["hull_capacity_t"],
        bulk_round_trip_days=BULK_FLEET_INIT["belt"]["round_trip_days"],
        crew_charter_daily=int(_cc("belt") * scale) if _cc("belt") > 0 else 0,
    )
    return {"america": america, "europe": europe, "earth_rest": earth_rest, "mars": mars, "belt": belt}
