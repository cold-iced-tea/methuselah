"""Leading founding houses as individual strategic actors (zero hardcoded splurge share).

Models 60 leading founding-shareholder houses carved out of the shareholder
cohorts while preserving exact share, deposit, and loan conservation. Each
house chooses among 12 real uses of money (including hoarding, capital flight
to Europe, and leaving Ceres) by comparing expected marginal value from its
own local state, peer rivals, clients, standing, heirs, threat, and temperament.

Strictly never reads evaluation metrics such as median_savings or top_tenth_share.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field
from typing import Any

from .names import generate_name

DEFAULT_HOUSE_COUNT = 60
DEFAULT_SHARES_PER_HOUSE = 200  # 60 * 200 = 12,000 of 60,000 founding shares (20%)

ALL_HOUSE_PRESSURES = (
    "clients",
    "standing",
    "rivals",
    "heirs",
    "threat",
    "hoarding_risk",
)

DEFAULT_EVENT_WEIGHTS: dict[str, float] = {
    "base": 0.10,
    "ambition_standing": 0.46,
    "client": 0.40,
    "threat": 0.30,
    "heir": 0.18,
}
EVENT_STANDING_GAIN = 4.2

HOUSE_SPEND_CATEGORIES = (
    "living_staff",
    "grown_food",
    "drugs",
    "art_education",
    "venture_loan",
    "debt_vote_buy",
    "gifts_clients",
    "public_works",
    "event_sponsorship",
    "europe_transfer",
    "left_ceres",
)

_HOUSE_SUFFIXES = (
    "House", "Line", "Trust", "Holdings", "Estate", "Kin", "Table", "Factor",
)
_EVENT_KINDS = (
    "dockside games", "ring regatta", "harvest supper", "foundry contest",
    "corridor procession", "winter bazaar", "memory vigil", "apprentice trials",
)
_EVENT_PLACES = (
    "docks-concourse", "inner-rings-commons", "middle-rings-plaza", "outer-rings-terrace",
)


@dataclass(slots=True)
class House:
    id: str
    name: str
    head_name: str
    head_age: int
    ring: str
    bank_id: str
    shares: int
    cash: int
    deposit: int
    debt: int
    heirs: int
    dependents: int
    elder_grip: float          # 0..1: older/stubborn elders resist releasing cash to heirs
    clients: int               # followers relying on the house for work, help, occasions
    proxied_votes: int         # extra non-serious votes aligned with the house
    standing: float            # 0..100 visible reputation (decays monthly)
    threat: float              # 0..100 visible anger/refusal-to-serve/levy pressure
    rivals: list[str]
    # Temperament traits (continuous, seeded per house — produces misers, builders, gamblers, patrons)
    miserliness: float         # 0..1 preference for keeping a cash/deposit cushion
    ambition: float            # 0..1 weight on standing & beating rivals
    risk_appetite: float       # 0..1 willingness to borrow or invest in ventures
    civic_sense: float         # 0..1 weight on public works, air, client welfare
    patience: float            # 0..1 willingness to keep money on Ceres vs exiting to Europe
    europe_assets: int = 0
    last_spend_month: int = 0
    missed_debt_months: int = 0
    exited: bool = False
    strike_months: int = 0
    # Cumulative spend ledger by category (real transfers only)
    spend_by_cat: dict[str, int] = field(default_factory=dict)
    events_sponsored: int = 0

    @property
    def account_id(self) -> str:
        return f"house:{self.id}"

    @property
    def wealth(self) -> int:
        return self.cash + self.deposit

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "House":
        return cls(**data)


def default_pressure_flags() -> dict[str, bool]:
    return {k: True for k in ALL_HOUSE_PRESSURES}


def make_house_name(rng: random.Random, used: set[str]) -> tuple[str, str]:
    for _ in range(40):
        head = generate_name(rng)
        surname = head.split()[-1]
        suf = rng.choice(_HOUSE_SUFFIXES)
        hname = f"{surname} {suf}"
        if hname not in used:
            used.add(hname)
            return head, hname
    head = generate_name(rng)
    return head, f"{head.split()[-1]} {len(used) + 1}"


def choose_house_action(
    h: House,
    *,
    peer_standing_avg: float,
    peer_clients_avg: float,
    local_unemp_rate: float,
    local_food_stress: float,
    air_health: float,
    bank_apr_bps: int,
    europe_open: bool,
    pressures: dict[str, bool],
    rng: random.Random,
    event_weights: dict[str, float] | None = None,
) -> tuple[str, int]:
    """Return (chosen_option, budget_scrip) from expected marginal value of the house's own state.

    Public events (`event_sponsorship`) have NO special bonus making them the best answer;
    they compete directly against hoarding, living well, drugs, art/education, ventures,
    buying votes, client gifts, public works, Europe flight, and leaving Ceres.
    """
    if h.exited:
        return "hoard", 0

    w = h.wealth
    if w <= 0 and h.debt >= h.shares * 25_000:
        return "hoard", 0

    p_clients = pressures.get("clients", True)
    p_standing = pressures.get("standing", True)
    p_rivals = pressures.get("rivals", True)
    p_heirs = pressures.get("heirs", True)
    p_threat = pressures.get("threat", True)
    p_hoard_risk = pressures.get("hoarding_risk", True)

    rival_stand_gap = max(0.0, peer_standing_avg - h.standing) / 100.0 if p_rivals else 0.0
    rival_cli_gap = max(0.0, (peer_clients_avg - h.clients) / max(1.0, peer_clients_avg)) if (p_rivals and p_clients) else 0.0
    standing_need = (max(0.0, 75.0 - h.standing) / 75.0 + rival_stand_gap * 1.4) if p_standing else 0.0
    client_need = (max(0.0, 1.0 - h.clients / 260.0) + rival_cli_gap * 1.2) if p_clients else 0.0
    heir_push = ((h.heirs + 0.5 * h.dependents) / 6.0) * (1.0 - 0.55 * h.elder_grip) if p_heirs else 0.0
    threat_lvl = (h.threat / 100.0) if p_threat else 0.0
    hoard_ratio = min(3.0, w / max(50_000.0, h.shares * 1500.0))
    hoard_exposure = hoard_ratio * (0.4 + 0.8 * local_unemp_rate + 0.5 * local_food_stress) if p_hoard_risk else 0.0
    apr_pct = bank_apr_bps / 100.0

    # Marginal value scores for each option (all normalized near 0..2.5; noise lets temperaments diverge)
    ew = event_weights if event_weights is not None else DEFAULT_EVENT_WEIGHTS
    scores: dict[str, float] = {
        "hoard": 0.48 + h.miserliness * 0.95 + (0.04 * apr_pct) - 0.22 * hoard_exposure - 0.30 * threat_lvl,
        "living_staff": 0.22 + (1.0 - h.miserliness) * 0.55 + 0.45 * heir_push - 0.12 * threat_lvl,
        "grown_food": 0.24 + (1.0 - h.miserliness) * 0.42 + 0.32 * heir_push,
        "drugs": 0.20 + (0.55 if h.head_age >= 65 else 0.25) + 0.20 * (1.0 - h.miserliness),
        "art_education": 0.16 + 0.50 * heir_push + 0.38 * h.ambition * standing_need + 0.18 * h.civic_sense,
        "venture_loan": 0.15 + 0.72 * h.risk_appetite * (1.0 - 0.5 * local_unemp_rate) - 0.025 * apr_pct,
        "debt_vote_buy": 0.14 + 0.58 * h.ambition * (0.3 + rival_stand_gap + rival_cli_gap) - 0.15 * h.civic_sense,
        "gifts_clients": 0.15 + 0.65 * h.civic_sense * client_need + 0.52 * threat_lvl * (0.35 + local_unemp_rate),
        "public_works": 0.12 + 0.62 * h.civic_sense * (0.2 + (100.0 - air_health) / 40.0) + 0.45 * threat_lvl + 0.28 * h.ambition * standing_need,
        # Public events compete on equal footing with no bonus forcing them above other uses
        "event_sponsorship": (
            ew["base"]
            + ew["ambition_standing"] * h.ambition * standing_need
            + ew["client"] * client_need
            + ew["threat"] * threat_lvl
            + ew["heir"] * heir_push
        ),
        "europe_transfer": (0.05 + 0.65 * (1.0 - h.patience) * (threat_lvl + 0.45 * hoard_exposure)) if europe_open else -9.0,
        "left_ceres": (0.02 + 0.85 * (1.0 - h.patience) * max(0.0, threat_lvl - 0.55) * (1.0 if h.debt < h.wealth else 0.4)) if europe_open else -9.0,
    }
    # Elders tightly gripping cash depress spending across non-hoard choices slightly
    grip_pen = 0.25 * h.elder_grip if p_heirs else 0.0
    for k in scores:
        if k not in ("hoard", "europe_transfer", "left_ceres", "drugs"):
            scores[k] -= grip_pen
        scores[k] += (rng.random() - 0.5) * 0.28

    choice = max(scores.items(), key=lambda kv: kv[1])[0]
    if choice == "hoard":
        return "hoard", 0

    # Budget is driven by the chosen pressure, wealth, and temperament — NOT a fixed splurge fraction
    if choice == "left_ceres":
        return "left_ceres", max(0, int(w * 0.85))
    if choice == "europe_transfer":
        frac = min(0.35, 0.08 + 0.20 * (1.0 - h.patience) + 0.10 * threat_lvl)
        return "europe_transfer", max(0, int(w * frac))

    base_frac = 0.04 + 0.11 * (1.0 - h.miserliness)
    if choice in ("event_sponsorship", "public_works", "venture_loan"):
        base_frac += 0.07 * h.ambition + 0.05 * h.risk_appetite
    elif choice in ("gifts_clients", "debt_vote_buy"):
        base_frac += 0.06 * client_need + 0.05 * threat_lvl
    elif choice == "living_staff":
        base_frac += 0.04 * heir_push
    elif choice == "drugs":
        base_frac = min(0.18, 0.03 + (0.05 if h.head_age >= 65 else 0.02))
    # Ambition + risk can push a house past its cash into borrowing (up to a real cap checked by the bank)
    budget = int(w * min(0.42, base_frac))
    if choice in ("event_sponsorship", "venture_loan", "debt_vote_buy") and h.risk_appetite > 0.65 and standing_need > 0.35:
        budget = max(budget, int(h.shares * 220 * (0.8 + h.risk_appetite)))
    return choice, max(0, budget)


def make_event_record(
    *,
    day: int,
    house: House,
    budget: int,
    reason: str,
    payees: dict[str, int],
    temp_jobs: int,
    rng: random.Random,
) -> dict[str, Any]:
    event_day = day + rng.randint(1, 29)
    return {
        "day": event_day,
        "announced_day": day,
        "sponsor_id": house.id,
        "sponsor_name": house.name,
        "kind": rng.choice(_EVENT_KINDS),
        "place": rng.choice(_EVENT_PLACES),
        "budget": budget,
        "paid_total": sum(payees.values()),
        "reason": reason,
        "payees": dict(payees),
        "temp_jobs": temp_jobs,
    }
