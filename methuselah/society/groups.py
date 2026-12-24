"""Aggregate population cohorts for scaling Ceres to ~1.5 million residents.

Every cohort holds exact integer counts, whole-scrip cash, deposits, and
founding shares. Individuals promoted out of a cohort via `person(id)` are
subtracted exactly once and persisted forever so nothing is double-counted.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

TOTAL_POPULATION_DEFAULT = 1_500_000
DEFAULT_INDIVIDUALS = 5_000

RING_HOME_PLACE = {
    "company-decks": "old-company-decks-3",
    "inner": "inner-rings-commons",
    "middle": "middle-rings-plaza",
    "outer": "outer-rings-terrace",
}

RENT_BY_RING = {
    "company-decks": 17,
    "inner": 14,
    "middle": 29,
    "outer": 80,
}

TRADE_TO_EMPLOYER = {
    "refinery": "occator-refinery",
    "power": "ceres-power",
    "air": "ishaan-air-plant",
    "food": "ceres-vats",
    "repair": "repair-yard",
    "port": "port-office",
    "hiring": "hiring-hall",
    "civic": "ceres-council",
    "clinic": "clinic-spinning-ward",
    "services": "ring-housing",
    "unemployed": None,
}

TRADE_TO_SKILL = {
    "refinery": "zero-g-rigging",
    "power": "life-support",
    "air": "life-support",
    "food": "galley-craft",
    "repair": "hull-and-seals",
    "port": "manifest-and-ledger",
    "hiring": "cargo-handling",
    "civic": "civic-records",
    "clinic": "spin-ward-care",
    "services": "station-stewardship",
    "unemployed": "cargo-handling",
}

AGE_BANDS = (
    ("young", 52, 18, 35),
    ("mid", 34, 36, 55),
    ("old", 14, 56, 76),
)

RING_WEIGHTS = (
    ("company-decks", 44),
    ("inner", 28),
    ("middle", 20),
    ("outer", 8),
)

TRADE_WEIGHTS = (
    ("refinery", 11),
    ("power", 6),
    ("air", 6),
    ("food", 14),
    ("repair", 10),
    ("port", 7),
    ("hiring", 12),
    ("civic", 5),
    ("clinic", 5),
    ("services", 16),
    ("unemployed", 8),
)

# Per-capita starting checking (`money`) and savings (`deposit`) by means band
# Both are REAL bank deposit liabilities of `bank_id` (no unbacked parallel cash pool!)
# Tuned to match docs/economy-design.md: H_ns avg ~1,389 deposit, H_sh avg ~16,667 deposit
MEANS_BANDS = {
    "poor": (240, 120),
    "modest": (560, 440),
    "comfortable": (920, 1280),
    "wealthy": (1800, 3200),
}

# Means distribution conditioned on home ring
MEANS_BY_RING = {
    "company-decks": (("poor", 48), ("modest", 42), ("comfortable", 10), ("wealthy", 0)),
    "inner": (("poor", 25), ("modest", 48), ("comfortable", 24), ("wealthy", 3)),
    "middle": (("poor", 8), ("modest", 30), ("comfortable", 46), ("wealthy", 16)),
    "outer": (("poor", 0), ("modest", 10), ("comfortable", 38), ("wealthy", 52)),
}


@dataclass(slots=True)
class Cohort:
    id: str
    ring: str
    trade: str
    age_band: str
    means_band: str
    shareholder: bool
    count: int
    employed: int
    money: int
    deposit: int
    shares: int = 0
    serious: bool = False  # founding families who work duty shifts & refuse proxies
    proxied_shares: int = 0
    proxy_company: str | None = None
    rent_per_day: int = 17
    wage_per_day: int = 44
    bank_id: str = "ceres-credit"  # primary bank holding money + deposit + debt
    debt: int = 0                  # exact loan liability owed to bank_id
    drug_coverage: float = 1.0     # 0..1 long-life dose coverage (patients only)
    on_drugs: bool = False         # true if cohort takes regular Earth maintenance doses
    credit_score: int = 90         # 10..100 underwriting quality
    missed_debt_months: int = 0
    default_cooldown_months: int = 0
    europe_debt: int = 0           # direct loan from European banks against founding share collateral
    collateral_shares: int = 0     # shares pledged to Europe
    europe_missed_months: int = 0

    @property
    def account_id(self) -> str:
        return f"cohort:{self.id}"


def cohort_key(ring: str, trade: str, age_band: str, means_band: str, shareholder: bool) -> str:
    return f"{ring}|{trade}|{age_band}|{means_band}|{1 if shareholder else 0}"


def _split_integer(total: int, weights: tuple[tuple[str, int], ...]) -> list[tuple[str, int]]:
    """Deterministically split an integer across weighted buckets summing EXACTLY to total."""
    if total <= 0:
        return [(k, 0) for k, _ in weights]
    wsum = sum(w for _, w in weights)
    raw = [(k, (total * w) // wsum, (total * w) % wsum) for k, w in weights]
    assigned = sum(q for _, q, _ in raw)
    rem = total - assigned
    order = sorted(range(len(raw)), key=lambda i: -raw[i][2])
    counts = [q for _, q, _ in raw]
    for i in range(rem):
        counts[order[i % len(order)]] += 1
    return [(raw[i][0], counts[i]) for i in range(len(raw))]


def build_cohorts(
    group_population: int,
    shareholder_target: int,
    rng: random.Random,
) -> dict[str, Cohort]:
    """Partition `group_population` into exact whole-number cohorts.

    `shareholder_target` people hold 1 founding share each (the rest of the
    60,000 shares are held by individuals if any, so total shares == 60,000).
    """
    cohorts: dict[str, Cohort] = {}
    if group_population <= 0:
        return cohorts

    sh_remaining = max(0, min(shareholder_target, group_population))

    # Split total population cleanly across (ring, trade, age_band, means_band)
    ring_splits = _split_integer(group_population, RING_WEIGHTS)
    buckets: list[tuple[str, str, str, str, int]] = []
    for ring, r_cnt in ring_splits:
        if r_cnt <= 0:
            continue
        trade_splits = _split_integer(r_cnt, TRADE_WEIGHTS)
        for trade, t_cnt in trade_splits:
            if t_cnt <= 0:
                continue
            age_splits = _split_integer(t_cnt, tuple((a, w) for a, w, _, _ in AGE_BANDS))
            for age_band, a_cnt in age_splits:
                if a_cnt <= 0:
                    continue
                means_splits = _split_integer(a_cnt, MEANS_BY_RING[ring])
                for means_band, m_cnt in means_splits:
                    if m_cnt > 0:
                        buckets.append((ring, trade, age_band, means_band, m_cnt))

    # Assign founding shares preferentially to established older/wealthier/middle/outer families
    # (mirrors docs/history.md: descendants of the 2105 workers, ~4% of residents)
    def sh_priority(b: tuple[str, str, str, str, int]) -> int:
        ring, _, age_band, means_band, _ = b
        score = 0
        if ring == "outer":
            score += 4
        elif ring == "middle":
            score += 3
        elif ring == "inner":
            score += 2
        if means_band == "wealthy":
            score += 3
        elif means_band == "comfortable":
            score += 2
        if age_band == "old":
            score += 2
        elif age_band == "mid":
            score += 1
        return score

    # Allocate shareholders deterministically across buckets (heavier in higher-priority groups)
    sh_alloc: dict[int, int] = {}
    if sh_remaining > 0:
        weights_sh = []
        for idx, b in enumerate(buckets):
            # Keep every ring/age represented among descendants of 2105 workers
            w = max(1, (sh_priority(b) + 1) ** 2) * b[4]
            weights_sh.append((idx, w))
        wsum = sum(w for _, w in weights_sh)
        left = sh_remaining
        for idx, w in weights_sh:
            want = (sh_remaining * w) // wsum
            take = min(want, buckets[idx][4], left)
            if take > 0:
                sh_alloc[idx] = take
                left -= take
        if left > 0:
            order = sorted(range(len(buckets)), key=lambda i: (-sh_priority(buckets[i]), -buckets[i][4]))
            for idx in order:
                if left <= 0:
                    break
                cap = buckets[idx][4] - sh_alloc.get(idx, 0)
                if cap > 0:
                    take = min(cap, left)
                    sh_alloc[idx] = sh_alloc.get(idx, 0) + take
                    left -= take

    wage_map = {
        "refinery": 56,
        "power": 54,
        "air": 54,
        "food": 42,
        "repair": 56,
        "port": 52,
        "hiring": 40,
        "civic": 54,
        "clinic": 54,
        "services": 44,
        "unemployed": 0,
    }

    for idx, (ring, trade, age_band, means_band, cnt) in enumerate(buckets):
        sh_cnt = sh_alloc.get(idx, 0)
        non_sh_cnt = cnt - sh_cnt
        base_cash, base_dep = MEANS_BANDS[means_band]
        rent = RENT_BY_RING[ring]
        wage = wage_map[trade]

        if non_sh_cnt > 0:
            cid = cohort_key(ring, trade, age_band, means_band, False)
            bank_id = "usna-finance" if ((idx * 7 + (0 if age_band == "young" else 3)) % 10 < 3) else "ceres-credit"
            debt_pc = 480 if means_band == "poor" else (620 if means_band == "modest" else (720 if means_band == "comfortable" else 500))
            on_drugs = means_band == "wealthy" or (ring == "outer" and age_band in ("mid", "old")) or (means_band == "comfortable" and age_band == "old")
            cohorts[cid] = Cohort(
                id=cid,
                ring=ring,
                trade=trade,
                age_band=age_band,
                means_band=means_band,
                shareholder=False,
                count=non_sh_cnt,
                employed=0 if trade == "unemployed" else non_sh_cnt,
                money=non_sh_cnt * base_cash,
                deposit=non_sh_cnt * base_dep,
                shares=0,
                serious=False,
                rent_per_day=rent,
                wage_per_day=wage,
                bank_id=bank_id,
                debt=non_sh_cnt * debt_pc,
                on_drugs=on_drugs,
                drug_coverage=1.0,
                credit_score=68 if means_band == "poor" else (82 if means_band == "modest" else 92),
            )

        if sh_cnt > 0:
            cid = cohort_key(ring, trade, age_band, means_band, True)
            bank_id = "usna-finance" if ((idx * 3 + 1) % 10 < 3) else "ceres-credit"
            # Serious families lean toward outer/middle/inner service-keepers (~38% of holders)
            serious = (ring in ("outer", "middle") and trade in ("civic", "power", "refinery", "clinic", "repair")) or (
                age_band == "old" and rng.random() < 0.45
            )
            cohorts[cid] = Cohort(
                id=cid,
                ring=ring,
                trade=trade,
                age_band=age_band,
                means_band=means_band,
                shareholder=True,
                count=sh_cnt,
                employed=0 if trade == "unemployed" else sh_cnt,
                money=sh_cnt * max(4000, base_cash * 3),
                deposit=sh_cnt * max(12600, base_dep * 4),
                shares=sh_cnt,
                serious=serious,
                rent_per_day=rent,
                wage_per_day=wage,
                bank_id=bank_id,
                debt=sh_cnt * 5000,
                on_drugs=True,
                drug_coverage=1.0,
                credit_score=90,
            )

    return cohorts


def age_for_band(band: str, rng: random.Random) -> int:
    for b, _, lo, hi in AGE_BANDS:
        if b == band:
            return rng.randint(lo, hi)
    return rng.randint(22, 42)
