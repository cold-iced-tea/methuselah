"""Compact simulation data models for the living station (stdlib only)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class Place:
    id: str
    name: str
    ring: str
    kind: str
    open_days: int
    open_from: int
    open_to: int
    rent_per_day: int  # 0 if non-residential


@dataclass(slots=True)
class Routine:
    """Weekly routine with standing rules shared by residents (and future players)."""

    days_mask: int  # bit 0 = mon .. bit 6 = sun
    work_start_hour: int
    work_end_hour: int
    sleep_start_hour: int
    sleep_end_hour: int
    work_place: str | None
    home_place: str
    auto_buy_meal: bool = True
    auto_seek_job: bool = True
    auto_train: bool = True


@dataclass(slots=True)
class Good:
    id: str
    name: str
    unit: str
    stock: int
    price: int
    base_price: int
    target_days: int
    import_price: int  # landed cost per unit from off-station
    made_today: int = 0
    used_today: int = 0
    made_per_day: int = 0
    used_per_day: int = 0
    shortage_days: int = 0
    shortage_today: bool = False
    pending_import_qty: int = 0
    pending_import_day: int = -1
    ordered_import_total: int = 0
    shipped_export_total: int = 0
    produced_total: int = 0
    consumed_total: int = 0
    start_stock: int = 0
    in_transit_in: int = 0
    unit_cost: int = 0
    markup_bps: int = 1800        # 18.0% adaptive markup (NO 65% cap!)
    peak_markup_bps: int = 1800
    expected_used_per_day: int = 0


@dataclass(slots=True)
class Employer:
    id: str
    name: str
    place: str
    kind: str
    skill_id: str
    owner_id: str | None
    cash: int
    wage: int  # per shift (daily pay)
    base_wage: int
    target_staff: int
    min_staff: int
    staff: int = 0
    status: str = "open"  # open|strained|failed
    unfilled_days: int = 0
    loss_days: int = 0
    revenue_today: int = 0
    payroll_today: int = 0
    hours_cut: bool = False
    includes_meal: bool = False
    earth_owned_pct: int = 0  # share of surplus remitted off-station
    equipment_health: int = 100  # 0..100, decays with use, fixed by parts/imports
    productivity_bonus: float = 1.0  # grows from capital imports
    last_layoff_day: int = -999
    founded_day: int = 0
    bank_id: str = "ceres-credit"  # primary bank holding cash deposit & debt
    debt: int = 0                  # exact loan liability owed to bank_id
    fixed_capital: int = 0         # book value of plant/rigs/ships (depreciated daily)
    overhead_per_day: int = 0      # fixed lease/upkeep paid even at staff == 0
    depreciation_per_day: int = 0
    receivables: int = 0           # unpaid export invoices in transit
    payables: int = 0              # unpaid import invoices in transit
    markup_bps: int = 1800         # adaptive markup (no 65% cap)
    peak_markup_bps: int = 1800
    revenue_month: int = 0
    cost_month: int = 0
    profit_month: int = 0
    debt_defaults: int = 0
    restructures: int = 0
    vital: bool = False
    is_bank: bool = False


@dataclass(slots=True)
class Ship:
    id: str
    name: str
    kind: str  # scheduled|independent
    berth: str
    yard: str
    route: str
    state: str  # docked|outbound|away|inbound
    cycle_days: int
    voyage_days: int
    dock_stay_days: int
    next_depart_min: int
    state_until_min: int
    last_depart_min: int
    arrive_min: int | None
    crew_ids: list[str] = field(default_factory=list)
    hired_hand_ids: list[str] = field(default_factory=list)
    open_berth_pay: int = 0
    open_berth_role: str | None = None
    open_berth_days: int = 0
    cargo_water: int = 0
    voyages_done: int = 0
    delayed_days: int = 0


@dataclass(slots=True)
class Loan:
    id: int
    borrower_id: str  # person id or employer id
    borrower_is_employer: bool
    principal: int
    remaining: int
    daily_payment: int
    rate_bps_month: int
    opened_day: int
    missed_days: int = 0
    status: str = "active"  # active|repaid|defaulted


@dataclass(slots=True)
class Person:
    id: str
    name: str
    age: int
    written: bool
    home: str
    place: str
    to: str | None
    depart_min: int
    arrive_min: int | None
    doing: str  # work|sleep|travel|leisure|train|sick|away
    employer: str | None
    money: int
    deposit: int  # savings deposited with ceres-credit (earns interest, funds real loans)
    skills: dict[str, int]  # skill_id -> level (0..1000)
    ties: list[list[object]]  # [[target_id, kind, trust], ...]
    ambition: str
    health: int  # 0..100
    fed_today: int  # meals eaten today
    seeking: bool
    job_title: str | None
    wage: int
    routine: Routine
    ship_id: str | None = None
    sick_days: int = 0
    missed_meals: int = 0
    unemployed_days: int = 0
    bot_payments_left: int = 0
    owns_bot: bool = False
    training_skill: str | None = None
    training_days_left: int = 0
    rent_arrears: int = 0
    credit_score: int = 100
    last_layoff_emp: str | None = None
    last_layoff_day: int = -999
    goal_peak_savings: int = 0
    goal_missed_logged: bool = False
    bank_id: str = "ceres-credit"
    debt: int = 0
    drug_coverage: float = 1.0     # 0..1 coverage for long-life maintenance doses
    on_drugs: bool = False
    # Certificates are separate from skill level (earned through long apprenticeships alongside work)
    certs: list[str] = field(default_factory=list)
    missed_debt_months: int = 0
    dependents: int = 0
    choices_total: int = 0
    # Compact ring buffer of recent choices: [day, reason_text]
    choices: list[list[object]] = field(default_factory=list)
