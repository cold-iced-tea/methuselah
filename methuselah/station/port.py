"""Visiting ship decision logic for one ship class (Belt Bulker).

Enforces Rule 6:
- Ships decide to call purely from their own voyage margin against a quoted
  rival alternative (24 Themis Depot), including actual berth/repair delays,
  actual prices, and actual missed fills.
- Air quality and unemployment NEVER enter this module. They can affect ships
  ONLY indirectly if bad air/unemployment causes real worker sickness, strikes,
  queue delays, or missed fuel/parts deliveries.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

from .config import StationConfig
from .recipes import SHIP_CALL_RECIPE


@dataclass(slots=True)
class PortTrafficState:
    """Observable shipping market state (no hidden air/unemployment terms)."""

    rival_capacity_calls: float = 20.0   # 24 Themis finite daily call capacity
    missed_fill_ema: float = 0.0         # rolling EMA of actual refused/missed calls (0..1)
    queue_delay_days: float = 0.0        # real queue delay from port-yard shift utilization
    ceres_share: float = 1.0             # fraction of potential fleet choosing Ceres
    calls_attempted_today: int = 0
    calls_completed_today: int = 0
    calls_refused_today: int = 0
    calls_diverted_rival_today: int = 0
    calls_cancelled_margin_today: int = 0
    calls_completed_total: int = 0
    calls_refused_total: int = 0
    last_ceres_margin: int = 0
    last_rival_margin: int = 0
    last_ceres_bill: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PortTrafficState":
        return cls(**data)


def seasonal_demand_calls(day: int, cfg: StationConfig) -> int:
    """Baseline daily Belt Bulker fleet arrivals modulated by Earth/Mars synodic waves.

    Earth synodic ~467 days (15.4 mo), Mars synodic ~1,161 days (38.2 mo).
    Modulation is modest (+/- 8%) so trade seasons are visible without breaking port flow.
    """
    earth_wave = math.cos(2.0 * math.pi * (day % cfg.earth_synodic_days) / cfg.earth_synodic_days)
    mars_wave = math.cos(2.0 * math.pi * (day % cfg.mars_synodic_days) / cfg.mars_synodic_days)
    mult = 1.0 + 0.05 * earth_wave + 0.03 * mars_wave
    return max(1, int(round(cfg.base_calls_per_day * mult)))


def compute_ship_demand_today(
    *,
    day: int,
    cfg: StationConfig,
    state: PortTrafficState,
    prop_price: int,
    water_price: int,
    parts_price: int,
    berth_fee: int,
    yard_available_shifts: int,
    prop_stock_t: int,
    water_stock_t: int,
    parts_stock: int,
) -> dict[str, int]:
    """Compute how many ships decide to attempt calling at Ceres today.

    Purely driven by voyage margin vs 24 Themis rival quote, real delays,
    and real missed-fill history. Never reads air quality or unemployment.
    """
    potential_calls = seasonal_demand_calls(day, cfg)

    # Exact Ceres bill per call from SHIP_CALL_RECIPE
    ceres_bill = (
        SHIP_CALL_RECIPE.inputs["propellant"] * prop_price
        + SHIP_CALL_RECIPE.inputs["water"] * water_price
        + SHIP_CALL_RECIPE.inputs["parts"] * parts_price
        + berth_fee
    )

    # Real queue delay from actual port-yard shift capacity vs potential calls
    max_calls_by_shifts = yard_available_shifts // SHIP_CALL_RECIPE.worker_shifts
    if max_calls_by_shifts <= 0:
        state.queue_delay_days = 8.0
    elif max_calls_by_shifts < potential_calls:
        shortage_ratio = (potential_calls - max_calls_by_shifts) / potential_calls
        state.queue_delay_days = round(min(8.0, shortage_ratio * 10.0), 3)
    else:
        state.queue_delay_days = max(0.0, round(state.queue_delay_days * 0.7 - 0.1, 3))

    # If Ceres has restored live stocked tanks & berths, ships observing live port bulletins
    # discount stale missed-fill history so recovery can begin organically (Rule 5 & 6).
    tanks_ready = (
        prop_stock_t >= SHIP_CALL_RECIPE.inputs["propellant"] * 5
        and water_stock_t >= SHIP_CALL_RECIPE.inputs["water"] * 5
        and parts_stock >= SHIP_CALL_RECIPE.inputs["parts"] * 5
        and max_calls_by_shifts >= 5
    )
    effective_missed = state.missed_fill_ema * (0.35 if tanks_ready else 1.0)

    delay_cost = int(round(state.queue_delay_days * cfg.ship_delay_cost_per_day))
    reliability_cost = int(round(effective_missed * cfg.ship_missed_fill_penalty))

    ceres_margin = cfg.ship_voyage_revenue - cfg.ship_other_voyage_cost - ceres_bill - delay_cost - reliability_cost
    rival_margin = cfg.ship_voyage_revenue - cfg.ship_other_voyage_cost - cfg.rival_base_quote

    state.last_ceres_bill = ceres_bill
    state.last_ceres_margin = ceres_margin
    state.last_rival_margin = rival_margin

    # Heterogeneous route detour distribution across the fleet (spanning -20k to +40k around rival quote)
    # Each ship compares its own Ceres margin against its route-specific rival margin and > 0.
    want_ceres = 0
    want_rival = 0
    cancelled = 0
    rival_cap = int(round(state.rival_capacity_calls))

    for i in range(potential_calls):
        # Deterministic evenly spaced detour offset across the daily fleet (-18k .. +38k)
        frac = (i + 0.5) / potential_calls
        detour_offset = int(round(-18_000 + 56_000 * frac))
        ship_rival_margin = rival_margin - detour_offset

        if ceres_margin <= 0 and ship_rival_margin <= 0:
            cancelled += 1
        elif ceres_margin >= ship_rival_margin:
            want_ceres += 1
        else:
            # Ship prefers rival; only diverts if rival has remaining capacity!
            if want_rival < rival_cap:
                want_rival += 1
            elif ceres_margin > 0:
                want_ceres += 1
            else:
                cancelled += 1

    # When Ceres is visibly restocked and profitable, spot probe ships test the port
    if tanks_ready and ceres_margin > 0 and want_ceres < 6:
        probe = min(6 - want_ceres, want_rival + cancelled)
        want_ceres += probe
        if want_rival >= probe:
            want_rival -= probe
        else:
            rem = probe - want_rival
            want_rival = 0
            cancelled = max(0, cancelled - rem)

    # Rival expands capacity slowly only when Ceres is uncompetitive and rival is full
    if want_rival >= rival_cap and ceres_margin < rival_margin:
        state.rival_capacity_calls = round(min(cfg.rival_max_capacity_calls, state.rival_capacity_calls + 0.03), 3)
    elif want_rival < rival_cap * 0.5 and state.rival_capacity_calls > cfg.rival_initial_capacity_calls:
        state.rival_capacity_calls = round(max(cfg.rival_initial_capacity_calls, state.rival_capacity_calls - 0.01), 3)

    state.ceres_share = round(want_ceres / max(1, potential_calls), 4)
    state.calls_diverted_rival_today = want_rival
    state.calls_cancelled_margin_today = cancelled

    return {
        "potential_calls": potential_calls,
        "want_ceres": want_ceres,
        "want_rival": want_rival,
        "cancelled": cancelled,
        "ceres_bill": ceres_bill,
        "ceres_margin": ceres_margin,
        "rival_margin": rival_margin,
    }


def record_port_outcome(state: PortTrafficState, attempted: int, completed: int, refused: int) -> None:
    """Update rolling missed-fill EMA from actual today's refusals."""
    state.calls_attempted_today = attempted
    state.calls_completed_today = completed
    state.calls_refused_today = refused
    state.calls_completed_total += completed
    state.calls_refused_total += refused
    if attempted > 0:
        today_miss = refused / attempted
        state.missed_fill_ema = round(0.85 * state.missed_fill_ema + 0.15 * today_miss, 5)
    else:
        # Decay very slowly if no ships attempted
        state.missed_fill_ema = round(state.missed_fill_ema * 0.99, 5)
