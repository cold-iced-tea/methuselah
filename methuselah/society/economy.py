"""Stock-Flow Consistent (SFC) banking, trade-partner, and goods-in-transit core.

Design sources (see docs/economy.md and docs/economy-design.md):
- Caiani et al. (2016), JEDC 69: endogenous bank money (loans create deposits,
  repayments destroy them, defaults write down bank equity), capital-adequacy
  (CAR) credit rationing so banks can lose money and still lend, adaptive
  cost-plus markup pricing (no artificial markup cap).
- Poledna et al. (2023), EER 151: small-open-economy closure, dual insolvency
  (illiquid + negative equity), stock-flow calibrated sector accounts.
- docs/economy.md & docs/history.md: 2180 Ceres, 30% USNA finance share,
  closed multilateral triangle (Earth/Mars/Metal Belt), unnamed bulk tanker
  fleet, real light-time step size vs voyage-time cargo lag, inelastic
  essential long-life drugs with separate maker (earth-clinics) and
  shipper/financier (usna-shipping) accounts.

Every quantity and scrip amount is an exact Python integer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Good specifications: (id, name, unit, base_price, target_days, partner, voy_lo, voy_hi, import_price)
GOOD_SPECS: tuple[tuple[str, str, str, int, int, str | None, int, int, int], ...] = (
    ("water",        "Water",               "t",    25,  10, None,    0,   0,  38),
    ("propellant",   "Propellant",          "t",    34,  10, None,    0,   0,  52),
    ("power",        "Power",               "unit", 10,   4, None,    0,   0,  28),
    ("food",         "Food",                "meal",  6,  14, "mars", 75, 105,   6),
    ("plastics",     "Plastics & Bulk",     "unit", 22,  25, "mars", 75, 105,  22),
    ("metals",       "Structural Metals",   "unit", 32,  25, "belt", 35,  65,  32),
    ("parts",        "Parts",               "unit", 40,  16, "belt", 35,  65,  40),
    ("chips_robots", "Chips & Robots",      "unit", 120, 45, "earth",120, 160, 120),
    ("drugs",        "Long-Life Drugs",     "dose",  85, 45, "earth",110, 150,  85),
)

GOOD_SPEC_MAP = {row[0]: row for row in GOOD_SPECS}

# Separate maker vs shipper/financier shares for Earth long-life drugs (owner still deciding lore split)
DRUG_MAKER_PCT = 72     # earth-clinics (European/Earth clinics & dose makers)
DRUG_SHIPPER_PCT = 28   # usna-shipping (American shipping, insurance & financing)

# Vital monopolies that restructure (ownership dilutes) instead of disappearing
VITAL_FIRMS = frozenset({"occator-refinery", "ceres-power", "ishaan-air-plant", "ceres-credit"})

# Unnamed bulk tanker fleets carrying ~319M t/yr of Ceres water/propellant exports (separate from the 6 named ships)
BULK_FLEET_INIT: dict[str, dict[str, int]] = {
    "earth": {"hulls": 806, "hull_capacity_t": 100_000, "round_trip_days": 294},
    "mars":  {"hulls": 738, "hull_capacity_t":  80_000, "round_trip_days": 194},
    "belt":  {"hulls": 563, "hull_capacity_t":  60_000, "round_trip_days": 114},
}


@dataclass(slots=True)
class BankState:
    """Real double-entry balance sheet for a Ceres bank (endogenous money)."""

    id: str                      # "ceres-credit" or "usna-finance"
    name: str
    deposits: int                # liability: sum of all checking + savings held here
    loans: int                   # asset: sum of all loans owed to this bank
    ext_reserves: int            # asset: external clearing reserves / nostro claims
    fixed_capital: int           # asset: vaults, terminals, buildings
    equity: int                  # capital: fixed_capital + loans + ext_reserves - deposits
    apr_loan_bps: int = 850      # 8.50% base loan APR
    apr_deposit_bps: int = 200   # 2.00% base deposit APR
    fee_bps: int = 40            # 0.40% clearing/banking fee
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
    owners: dict[str, int] = field(default_factory=dict)  # e.g. {"families": 100} or {"earth": 100}
    in_receivership_days: int = 0

    def car(self) -> float:
        """Capital adequacy ratio (equity / risk-weighted loans)."""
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
        expected_eq = self.fixed_capital + self.loans + self.ext_reserves - self.deposits
        if expected_eq != self.equity:
            raise AssertionError(
                f"Bank {self.id} BS broken: K({self.fixed_capital})+L({self.loans})+R({self.ext_reserves})"
                f"-D({self.deposits})={expected_eq} != equity({self.equity})"
            )

    def credit_multiplier(self) -> float:
        """Smooth CAR-based lending throttle (Caiani 2016): losing money slows lending, does not freeze it."""
        if self.status == "receivership":
            return 0.0
        c = self.car()
        if c >= 0.12:
            return 1.0
        if c >= 0.08:
            # 0.45..1.0 across 8%..12% CAR
            return 0.45 + 0.55 * ((c - 0.08) / 0.04)
        if c >= 0.02:
            # 0.10..0.45 across 2%..8% CAR (still lends viable working capital!)
            return 0.10 + 0.35 * ((c - 0.02) / 0.06)
        return 0.0

    def update_rates_and_status(self, default_rate_annual: float) -> bool:
        """Adjust APR spreads and bank status from CAR & losses. Returns True if newly entered receivership."""
        entered_rec = False
        c = self.car()
        risk_spread = int(min(450, max(0, default_rate_annual * 3000)))
        car_spread = 0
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
        # Preserve healthy ~4.5% minimum net interest margin when solvent
        self.apr_deposit_bps = max(50, min(400, min(200, self.apr_loan_bps - 500)))
        return entered_rec

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name,
            "deposits": self.deposits, "loans": self.loans,
            "ext_reserves": self.ext_reserves, "fixed_capital": self.fixed_capital,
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


@dataclass(slots=True)
class PartnerState:
    """Aggregate off-station trading partner (totals only, never populations)."""

    id: str                           # "earth", "mars", "belt"
    name: str
    clearing_balance: int             # net clearing position vs Ceres (+ partner owes Ceres? Wait: we keep Ceres bank R_ext = -sum(clearing_balance))
    trade_credit_net: int             # unpaid cargo invoices owed by partner to Ceres (+ means partner owes Ceres)
    credit_limit: int                 # max negative clearing balance before credit tightening / default
    light_minutes: int                # one-way light-time for public price quotes (step size is 1 day)
    cut_off: bool = False
    cut_off_day: int | None = None
    export_prices: dict[str, int] = field(default_factory=dict)   # price partner charges Ceres
    import_ceilings: dict[str, int] = field(default_factory=dict) # max price partner pays Ceres
    demand_daily: dict[str, int] = field(default_factory=dict)    # base Ceres export qty/day bought
    supply_cap_daily: dict[str, int] = field(default_factory=dict)# max import qty/day partner sells
    # Partner-to-partner multilateral clearing (daily base flow with Earth, closing the Solar System triangle!)
    earth_trade_daily: int = 0        # + means Earth pays this partner (Mars/Belt) per day via clearing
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
    # Separate maker vs shipper/financier revenue for Earth drugs
    drug_maker_rev_total: int = 0     # earth-clinics (72%)
    drug_shipper_rev_total: int = 0   # usna-shipping (28%)

    def credit_tightness(self) -> float:
        """0.3..1.0 multiplier on partner buying when its clearing position turns heavily negative."""
        if self.cut_off:
            return 0.0
        # clearing_balance is negative on partner when Ceres holds positive R_ext claim on partner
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
            "drug_maker_rev_total": self.drug_maker_rev_total,
            "drug_shipper_rev_total": self.drug_shipper_rev_total,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PartnerState":
        return cls(**data)


@dataclass(slots=True)
class CargoInTransit:
    """Physical cargo manifest with exact value, voyage time, and partial settlement."""

    id: int
    partner: str          # "earth" | "mars" | "belt"
    direction: str        # "import" | "export"
    good: str
    qty: int
    unit_price: int       # quoted price at dispatch
    contract_value: int
    paid_on_dispatch: int # 30% upfront; 70% settled on arrival (unless defaulted/refused)
    depart_day: int
    arrive_day: int
    firm_id: str          # Ceres firm buying (import) or selling (export)
    is_treaty: bool = False
    maker_share: int = 0  # earth-clinics portion (for drugs)
    shipper_share: int = 0 # usna-shipping portion (for drugs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "partner": self.partner, "direction": self.direction,
            "good": self.good, "qty": self.qty, "unit_price": self.unit_price,
            "contract_value": self.contract_value, "paid_on_dispatch": self.paid_on_dispatch,
            "depart_day": self.depart_day, "arrive_day": self.arrive_day,
            "firm_id": self.firm_id, "is_treaty": self.is_treaty,
            "maker_share": self.maker_share, "shipper_share": self.shipper_share,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CargoInTransit":
        return cls(**data)


def init_banks(total_deposits_init: int, total_loans_init: int) -> dict[str, BankState]:
    """Initialize Ceres Credit Union (70%) and USNA Finance (30%) with exact SFC balance sheets.

    At 1.5M baseline (M scrip):
      B_c: D=5,250M, L=4,620M (LDR 88%), R_ext=1,155M (LCR 22%), K=100M, Eq=625M (CAR 13.5%)
      B_u: D=2,250M, L=1,980M (LDR 88%), R_ext=535M  (LCR 23.8%), K=50M, Eq=315M (CAR 15.9%)
    """
    dep_u = (total_deposits_init * 30) // 100
    dep_c = total_deposits_init - dep_u
    loan_u = (total_loans_init * 30) // 100
    loan_c = total_loans_init - loan_u
    # External reserves sized to ~22% (Credit) and ~23.8% (USNA) of opening deposits
    rext_c = (dep_c * 220) // 1000
    rext_u = (dep_u * 238) // 1000
    k_c = max(1_000, (dep_c * 19) // 1000)   # ~100M at 5,250M
    k_u = max(500, (dep_u * 22) // 1000)     # ~50M at 2,250M
    eq_c = k_c + loan_c + rext_c - dep_c
    eq_u = k_u + loan_u + rext_u - dep_u

    bc = BankState(
        id="ceres-credit", name="Ceres Credit Union",
        deposits=dep_c, loans=loan_c, ext_reserves=rext_c,
        fixed_capital=k_c, equity=eq_c,
        owners={"families": 100},
    )
    bu = BankState(
        id="usna-finance", name="USNA Finance Branch",
        deposits=dep_u, loans=loan_u, ext_reserves=rext_u,
        fixed_capital=k_u, equity=eq_u,
        owners={"earth": 100},
    )
    bc.check_balance()
    bu.check_balance()
    return {"ceres-credit": bc, "usna-finance": bu}


def init_partners(rext_total: int) -> dict[str, PartnerState]:
    """Initialize Earth, Mars, and Metal Belt as closed-triangle partner totals.

    Exact clearing invariant at t=0:
        sum(p.clearing_balance) == -rext_total
    Baseline shares of clearing balance match docs/economy-design.md:
        Earth: -990/1690 (~58.6%), Mars: -400/1690 (~23.7%), Belt: -300/1690 (~17.7%).
    """
    m_bal = -(rext_total * 400) // 1690
    b_bal = -(rext_total * 300) // 1690
    e_bal = -rext_total - m_bal - b_bal

    # Daily partner demand/supply at 1.5M Ceres baseline (exact match to annual TFM):
    #   Earth: spot water ~66k t/d (~600M/yr @ 25), chips/robots ~46.8k/d (~2,050M/yr @ 120),
    #          drugs ~60.3k doses/d (~1,870M/yr @ 85). Water Agreement adds 274k t/d @ 18.
    #   Mars:  propellant ~278k t/d (~3,450M/yr @ 34), food ~600k meals/d (~1,314M/yr @ 6),
    #          plastics ~135k/d (~1,086M/yr @ 22).
    #   Belt:  water ~296k t/d (~2,700M/yr @ 25), metals ~72k/d (~841M/yr @ 32),
    #          parts ~35k/d (~511M/yr @ 40).
    # Closed multilateral triangle (partner-to-partner flows with Earth):
    #   Earth buys 1,050M/yr Mars bulk mfg (~2.877M/d) and 1,350M/yr Belt ore (~3.699M/d).
    scale = rext_total / 1_690_000_000 if rext_total > 0 else 1.0
    earth = PartnerState(
        id="earth", name="Earth (USNA / Europe / Japan)",
        clearing_balance=e_bal,
        trade_credit_net=0,
        credit_limit=max(10_000_000, int(12_000_000_000 * scale)),
        light_minutes=23,
        export_prices={"chips_robots": 120, "drugs": 85},
        import_ceilings={"water": 38, "propellant": 48},
        demand_daily={"water": int(66_000 * scale)},
        supply_cap_daily={"chips_robots": int(75_000 * scale), "drugs": int(95_000 * scale)},
        earth_trade_daily=0,
        bulk_hulls=BULK_FLEET_INIT["earth"]["hulls"],
        bulk_capacity_t=BULK_FLEET_INIT["earth"]["hull_capacity_t"],
        bulk_round_trip_days=BULK_FLEET_INIT["earth"]["round_trip_days"],
    )
    mars = PartnerState(
        id="mars", name="Mars Settlements & Depots",
        clearing_balance=m_bal,
        trade_credit_net=0,
        credit_limit=max(5_000_000, int(4_000_000_000 * scale)),
        light_minutes=13,
        export_prices={"food": 6, "plastics": 22},
        import_ceilings={"propellant": 54, "water": 36},
        demand_daily={"propellant": int(278_000 * scale)},
        supply_cap_daily={"food": int(1_100_000 * scale), "plastics": int(210_000 * scale)},
        earth_trade_daily=int(2_876_712 * scale),  # 1,050M/yr settled via multilateral clearing
        bulk_hulls=BULK_FLEET_INIT["mars"]["hulls"],
        bulk_capacity_t=BULK_FLEET_INIT["mars"]["hull_capacity_t"],
        bulk_round_trip_days=BULK_FLEET_INIT["mars"]["round_trip_days"],
    )
    belt = PartnerState(
        id="belt", name="Metal Belt Mining World",
        clearing_balance=b_bal,
        trade_credit_net=0,
        credit_limit=max(5_000_000, int(3_500_000_000 * scale)),
        light_minutes=16,
        export_prices={"metals": 32, "parts": 40},
        import_ceilings={"water": 39, "food": 11},
        demand_daily={"water": int(296_000 * scale)},
        supply_cap_daily={"metals": int(125_000 * scale), "parts": int(60_000 * scale)},
        earth_trade_daily=int(3_698_630 * scale),  # 1,350M/yr settled via multilateral clearing
        bulk_hulls=BULK_FLEET_INIT["belt"]["hulls"],
        bulk_capacity_t=BULK_FLEET_INIT["belt"]["hull_capacity_t"],
        bulk_round_trip_days=BULK_FLEET_INIT["belt"]["round_trip_days"],
    )
    return {"earth": earth, "mars": mars, "belt": belt}
