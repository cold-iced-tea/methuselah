"""Configuration and sourced parameter metadata for Stage 1 Ceres station core.

Every parameter carries its unit, plausible range, source, and provenance
('check', 'derived', or 'assumption') per Rule 11. All causal parameters are
serialized into save files so loading a saved world never silently alters rules.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

RULES_VERSION = "station-core-1.0"
SAVE_SCHEMA_VERSION = 1


PARAMETER_METADATA: dict[str, dict[str, Any]] = {
    "total_population": {
        "unit": "residents", "low": 800_000, "high": 2_500_000,
        "kind": "check", "source": "docs/history.md (2180 Ceres ~1.5M residents)",
    },
    "named_people_count": {
        "unit": "residents", "low": 15, "high": 30,
        "kind": "assumption", "source": "Stage 1 spec (~20 named people under identical rules)",
    },
    "total_founding_shares": {
        "unit": "certificates", "low": 40_000, "high": 80_000,
        "kind": "check", "source": "docs/history.md (~60,000 founding shares from 2105)",
    },
    "reactor_park_count": {
        "unit": "parks", "low": 6, "high": 10,
        "kind": "derived", "source": "7 x 4 GW parks = 28 GW (~11% reserve over 25.1 GW load); checks/work.md EPA Table 16",
    },
    "reactor_park_mw": {
        "unit": "MW", "low": 1_000, "high": 5_000,
        "kind": "check", "source": "checks/work.md EPA Table 16 (4 GW multi-unit nuclear park ~0.49 FTE/MW)",
    },
    "workshop_scale": {
        "unit": "multiplier", "low": 0.0, "high": 1.5,
        "kind": "assumption", "source": "Stage 5 placeholder scale (1.0 = 630k workers / 6,300 units/d; 0.5 = halved test)",
    },
    "base_calls_per_day": {
        "unit": "calls/day", "low": 40, "high": 80,
        "kind": "check", "source": "docs/port-paper-check.md & checks/work.md (~63 calls/day = 23,000/yr)",
    },
    "reactor_fuel_import_price": {
        "unit": "scrip/g", "low": 10, "high": 60,
        "kind": "assumption", "source": "Earth breeder fuel landed ($30M/t -> 3.42 scrip/MWh fuel cost)",
    },
    "parts_import_price": {
        "unit": "scrip/unit", "low": 60, "high": 220,
        "kind": "assumption", "source": "Landed industrial/ship/habitat composite repair part",
    },
    "parts_local_price": {
        "unit": "scrip/unit", "low": 70, "high": 250,
        "kind": "derived", "source": "Import price 120 + 20 port-yard handling/depot margin",
    },
    "power_base_tariff": {
        "unit": "scrip/MWh", "low": 8, "high": 25,
        "kind": "derived", "source": "Co-located nuclear tariff (~23% above 8.94 opex; ~1/4 Earth wholesale $45/MWh)",
    },
    "water_base_price": {
        "unit": "scrip/t", "low": 10, "high": 30,
        "kind": "derived", "source": "Polar ice melt cost (~11.9/t) + margin funding founding share water dividend",
    },
    "propellant_base_price": {
        "unit": "scrip/t", "low": 95, "high": 210,
        "kind": "derived", "source": "Water 16 + 6.5 MWh/t * 11 + labor/parts (~118/t opex) + ~15% margin",
    },
    "food_base_price": {
        "unit": "scrip/meal", "low": 2, "high": 6,
        "kind": "derived", "source": "Vat food opex ~1.95/meal + margin; 2 meals/d = 6/p/d (~13% household food share)",
    },
    "air_tariff_per_10_res": {
        "unit": "scrip/10-res/day", "low": 15, "high": 40,
        "kind": "derived", "source": "2.2 scrip/resident/day municipal air tariff paid by Council (opex ~1.83/res/d)",
    },
    "berth_fee_per_call": {
        "unit": "scrip/call", "low": 40_000, "high": 100_000,
        "kind": "derived", "source": "250 shifts * 190 wage + 285 MWh shore power + berth/drydock overhead",
    },
    "workshop_order_price": {
        "unit": "scrip/unit", "low": 16_000, "high": 22_000,
        "kind": "assumption", "source": "Fixed outside contract price for Stage 5 placeholder (~8% margin over 17.0k cost)",
    },
    "income_tax_bps": {
        "unit": "bps", "low": 400, "high": 2000,
        "kind": "derived", "source": "6% wage tax funding Council civic staff + municipal air tariff",
    },
    "corp_tax_bps": {
        "unit": "bps", "low": 1000, "high": 2500,
        "kind": "derived", "source": "18% corporate profit tax on accrual net profit",
    },
    "family_support_bps": {
        "unit": "bps", "low": 1500, "high": 3500,
        "kind": "assumption", "source": "20% of net wages shared with dependents identically by groups and named workers",
    },
    "rival_base_quote": {
        "unit": "scrip/call", "low": 220_000, "high": 280_000,
        "kind": "assumption", "source": "24 Themis remote ice depot quote + detour vs Ceres 216,850 base bill (checks/ceres.md)",
    },
    "rival_initial_capacity_calls": {
        "unit": "calls/day", "low": 10, "high": 35,
        "kind": "assumption", "source": "Initial finite capacity of 24 Themis rival fuel depot",
    },
    "earth_synodic_days": {
        "unit": "days", "low": 460, "high": 475,
        "kind": "check", "source": "checks/ships.md: Earth-Ceres synodic window 1.28 yr = 467 days",
    },
    "mars_synodic_days": {
        "unit": "days", "low": 1150, "high": 1170,
        "kind": "check", "source": "checks/ships.md: Mars-Ceres synodic window 3.18 yr = 1,161 days",
    },
    "habitat_loan_principal": {
        "unit": "scrip", "low": 10_000_000_000, "high": 30_000_000_000,
        "kind": "assumption", "source": "Domestic ceres-credit loan financing buried spinning cavern rings",
    },
    "share_loan_principal": {
        "unit": "scrip", "low": 20_000_000, "high": 120_000_000,
        "kind": "assumption", "source": "External europe-bank loan secured by numbered founding share certificates",
    },
    "share_collateral_unit_value": {
        "unit": "scrip/share", "low": 8_000, "high": 25_000,
        "kind": "assumption", "source": "Agreed foreclosure valuation per founding share certificate",
    },
}


@dataclass
class StationConfig:
    """All causal parameters for a Stage 1 world. Saved verbatim in checkpoints."""

    start_date: str = "2180-08-14"
    total_population: int = 1_500_000
    named_people_count: int = 20
    total_founding_shares: int = 60_000

    # Power parks (7 x 4 GW = 28 GW = 672,000 MWh/day)
    reactor_park_count: int = 7
    reactor_park_mw: int = 4_000

    # Stage 5 placeholder (fixed size, never dynamically resized)
    workshop_scale: float = 1.0
    workshop_base_batches_daily: int = 630  # 6,300 units/day -> 630,000 workers at 1.0x
    workshop_order_price: int = 18_500

    # Visiting ships (1 class: belt-bulker)
    base_calls_per_day: int = 63
    ship_voyage_revenue: int = 360_000
    ship_other_voyage_cost: int = 110_000
    ship_delay_cost_per_day: int = 10_000
    ship_missed_fill_penalty: int = 75_000
    rival_base_quote: int = 248_000
    rival_initial_capacity_calls: float = 20.0
    rival_max_capacity_calls: float = 48.0

    # Base prices (1 scrip ~ $1 USD)
    reactor_fuel_import_price: int = 30
    parts_import_price: int = 120
    parts_local_price: int = 140
    power_base_tariff: int = 11
    water_base_price: int = 16
    propellant_base_price: int = 135
    food_base_price: int = 3
    air_tariff_per_10_res: int = 22         # 2.2 scrip/resident/day
    berth_fee_per_call: int = 65_000

    # Ring rents (scrip/resident/day)
    rent_by_ring: dict[str, int] = field(default_factory=lambda: {
        "company-decks": 6,
        "inner": 9,
        "middle": 14,
        "outer": 26,
    })

    # Wages (scrip/worker/day)
    wages: dict[str, int] = field(default_factory=lambda: {
        "ceres-power": 210,
        "polar-ice": 200,
        "propellant-plant": 210,
        "ceres-vats": 160,
        "air-plant": 200,
        "ring-housing": 160,
        "port-yard": 190,
        "ceres-council": 190,
        "belt-workshop-placeholder": 155,
    })

    # Fiscal & financial rules
    income_tax_bps: int = 600               # 6%
    corp_tax_bps: int = 1800                # 18%
    family_support_bps: int = 2000          # 20% of net wages pooled for dependents
    dividend_payout_bps: int = 5000         # 50% of polar-ice monthly net profit above reserve
    dividend_reserve_days: int = 45         # keep 45 days trailing costs before paying dividend
    power_nonpayment_fine_bps: int = 1000   # 10% late penalty for both people and companies
    power_bid_ban_days: int = 30            # 30-day auction suspension on nonpayment

    # Loans
    habitat_loan_principal: int = 18_000_000_000
    habitat_loan_apr_bps: int = 600         # 6.0% APR (90M/mo interest)
    share_loan_principal: int = 60_000_000  # split between named shareholder & shareholder group
    share_loan_apr_bps: int = 650           # 6.5% APR
    share_collateral_unit_value: int = 12_000

    # Orbital / voyage timing (from checks/ships.md)
    earth_synodic_days: int = 467           # 1.28 yr = 15.4 mo
    mars_synodic_days: int = 1161           # 3.18 yr = 38.2 mo
    earth_freight_min_days: int = 300
    earth_freight_max_days: int = 540
    earth_fast_min_days: int = 170
    earth_fast_max_days: int = 240
    mars_fast_min_days: int = 130
    mars_fast_max_days: int = 210
    mars_freight_min_days: int = 300
    mars_freight_max_days: int = 520
    belt_parts_min_days: int = 60
    belt_parts_max_days: int = 140

    # Atmosphere physics (checks/life.md: BVAD 2022)
    o2_kg_per_person_day_x1000: int = 895   # 0.895 kg O2/person/day
    co2_baseline_ppm: int = 2_000           # healthy cavern habitat steady state
    co2_headache_ppm: int = 3_300           # 0.33 kPa 7-day <1% headache limit
    co2_ceiling_ppm: int = 5_200            # 0.52 kPa ISS historical ceiling
    co2_idlh_ppm: int = 40_000              # 4.0% NIOSH IDLH

    # Random operational wear shocks (deterministic from world RNG)
    enable_random_events: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StationConfig":
        return cls(**data)
