"""Traffic-derived port economy for Ceres ("Water built it, the port keeps it").

All ship classes, bottom-up fees (labor hours, parts, berth-days, crew shore
spend, brokerage/insurance), and traffic scale are visible, changeable inputs
independent of station population.

Traffic responds slowly to fuel price, berth queues, repair delays, and unrest:
if Ceres becomes expensive or unreliable, ships gradually shift to an unnamed
rival fuel stop (never scheduled). Water money (old founding families) and port
money (repair yard, docks, port office, crews, brokers) carry opposing council
interests around fuel prices and turnaround investment.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Bottom-up fee rates (matching docs/port-paper-check.md v2)
LABOR_RATE_PER_HR = 22         # scrip/worker-hr loaded yard/dock cost + margin
BERTH_BASE_PER_DAY = 1400      # scrip/berth-day base footprint
BERTH_PER_CREW_DAY = 90        # scrip/crew-member/berth-day support load

# Honest 1 power unit = 1 MWh energy per tonne of propellant (docs/minerals.md)
# Single switchable setting; Kash has not chosen final engine type yet (build on h2o2 for now).
PROPELLANT_MWH_PER_TONNE: dict[str, float] = {
    "h2o2": 6.16,            # 6.0 MWh/t practical electrolysis + 0.16 MWh/t ice melting
    "water_thermal": 0.35,   # 0.16 MWh/t ice melting + pumping/conditioning (no splitting)
}
WATER_MELT_MWH_PER_TONNE = 0.16


@dataclass(slots=True)
class ShipClass:
    id: str
    label: str
    owner_partner: str         # "belt" | "america"
    calls_per_year: int
    cycle_days: int
    crew: int
    stay_days: int
    prop_t: int
    water_t: int
    repair_hrs: int
    repair_parts: int
    cargo_t: int
    cargo_rate: float
    crew_shore_per_day: int
    broker_ins: int
    voyage_rev: int
    other_cost: int

    def call_fees(self, *, part_price: int = 68, labor_hr: int = LABOR_RATE_PER_HR) -> dict[str, int]:
        repair = self.repair_hrs * labor_hr + self.repair_parts * part_price
        cargo = int(round(self.cargo_t * self.cargo_rate))
        crew_sp = self.crew * self.crew_shore_per_day * self.stay_days
        berth = self.stay_days * (BERTH_BASE_PER_DAY + self.crew * BERTH_PER_CREW_DAY)
        return {
            "repair": repair,
            "cargo": cargo,
            "crew": crew_sp,
            "broker": self.broker_ins,
            "berth": berth,
        }

    def implied_fleet(self, scale: float = 1.0) -> int:
        return round(self.calls_per_year * scale * self.cycle_days / 365.0)


DEFAULT_SHIP_CLASSES: tuple[ShipClass, ...] = (
    ShipClass("belt-bulker",  "Belt ore bulkers & tugs",      "belt",    7800,  75, 14,  4, 1200,   300,  620, 120, 18000, 1.8, 320, 22000,  310_000,  85_000),
    ShipClass("freighter",    "Scheduled freighters",         "america", 2600, 180, 26,  6, 2200,   400, 1350, 320, 42000, 2.4, 480, 62000,  920_000, 280_000),
    ShipClass("liner",        "Passenger liners & ferries",   "america",  650, 150, 65,  5, 1800,   500, 1400, 280,  4000, 3.0, 560, 70000, 1_180_000, 420_000),
    ShipClass("prospector",   "Independent prospectors/tugs", "belt",   11000,  90,  5,  3,  220,    40,  180,  28,   300, 2.0, 240,  4500,   68_000,  18_000),
    ShipClass("water-tanker", "Water tankers (Vesta/Belt)",   "belt",     800, 160, 12,  5,  900, 25000,  650, 140, 25000, 1.0, 340, 32000,  690_000, 110_000),
    ShipClass("outer-tender", "Jupiter/outer-system tenders", "america",  150, 420, 38, 12, 4500,   600, 3200, 850, 12000, 3.5, 650, 95000, 2_100_000, 680_000),
)

# Yearly non-call port exports (separate from calling-fleet fees; see docs/port-paper-check.md v2)
DEFAULT_NON_CALL_EXPORTS_DAILY: dict[str, tuple[str, str, int]] = {
    # id -> (payer_partner, payee_employer, scrip_per_day)
    "major-refits":   ("america", "repair-yard",   1_506_849),  # ~550M/yr drydock refits & hull builds
    "crew-charters":  ("belt",    "belt-crews",    1_506_849),  # ~550M/yr Belt crew & salvage charters
    "clearing-broke": ("america", "claims-houses", 1_095_890),  # ~400M/yr Belt-Mars-Earth clearing & escrow
}

# Small Mars/Earth deep-space potable water baseline (~1.0M t/yr combined, replacing old 289.5M t/yr)
DEFAULT_MARS_EARTH_WATER_DAILY = 2740


# Per-class route alternative economics (detour cost in scrip/t fuel equivalent; None = no alternative)
# plus monthly contract-switching speed (liners/tenders change multi-year contracts slowly).
RIVAL_ROUTE_ECONOMICS: dict[str, tuple[float | None, float]] = {
    "water-tanker": (None, 0.0),      # Loads Ceres ice directly; no alternative hub in range
    "prospector":   (5.0,  0.012),    # Spot voyages, shortest contracts
    "belt-bulker":  (7.0,  0.008),    # Short ore-haul contracts
    "freighter":    (10.0, 0.005),    # Multi-year scheduled berth contracts
    "liner":        (14.0, 0.004),    # Fixed passenger schedules & hub connections
    "outer-tender": (16.0, 0.003),    # Long outer-system expedition contracts
}


def rival_fuel_cost_per_tonne(prop_type: str = "h2o2", power_price_mwh: int = 5) -> float:
    """Honest fuel production cost at a remote rival ice depot (same energy, ice, plant, crews
    plus ~16% remote-outpost logistics/capital/voyage premium over mature Ceres hub).
    """
    mwh = PROPELLANT_MWH_PER_TONNE.get(prop_type, 6.16)
    # Same energy & water feedstock + remote-outpost premium (~+16% over Ceres ~49 scrip/t for h2o2)
    base_energy = mwh * max(4.0, float(power_price_mwh)) * 1.08
    ice_plant_crew = 16.0 + 7.5
    return round(base_energy + ice_plant_crew, 2)


@dataclass(slots=True)
class PortTrafficState:
    traffic_scale: float = 1.0   # independent of total_population!
    traffic_share: dict[str, float] = field(default_factory=lambda: {sc.id: 1.0 for sc in DEFAULT_SHIP_CLASSES})
    call_accum: dict[str, float] = field(default_factory=lambda: {sc.id: 0.0 for sc in DEFAULT_SHIP_CLASSES})
    rival_capacity_share: float = 0.06  # Existing small rival depot (~6% of Ceres; expands slowly)
    rival_fuel_cost: float = 56.78
    berth_discount: float = 1.0         # Firms trim berth/cargo fees down to 0.85x when idle
    queue_days: float = 0.0
    repair_delay_days: float = 0.0
    rival_fuel_pressure: float = 0.0
    calls_total: int = 0
    calls_lost_total: int = 0
    prop_shipped_t: int = 0
    water_shipped_t: int = 0
    water_rev_total: int = 0
    port_rev_total: int = 0
    non_call_rev_total: int = 0
    last_calls_month: int = 0
    calls_month: int = 0

    def avg_traffic_share(self) -> float:
        if not self.traffic_share:
            return 1.0
        return sum(self.traffic_share.values()) / len(self.traffic_share)

    def update_monthly_attractiveness(
        self,
        *,
        prop_price: int,
        prop_base_price: int,
        dock_staff: int,
        dock_target: int,
        yard_staff: int,
        yard_target: int,
        yard_health: int,
        unemp_rate: float,
        air_health: float,
        prop_type: str = "h2o2",
        power_price_mwh: int = 5,
    ) -> float:
        """Shift ship traffic only when a rival is genuinely cheaper including detour cost,
        and strictly capped by what the rival has actually built (slow capacity expansion).
        """
        self.rival_fuel_cost = rival_fuel_cost_per_tonne(prop_type, power_price_mwh)
        dock_cap_ratio = dock_staff / max(1.0, float(dock_target))
        yard_cap_ratio = (yard_staff / max(1.0, float(yard_target))) * (0.6 + 0.4 * yard_health / 100.0)
        self.queue_days = max(0.0, (1.0 - dock_cap_ratio) * 6.0)
        self.repair_delay_days = max(0.0, (1.0 - yard_cap_ratio) * 5.0)
        unrest = max(0.0, (unemp_rate - 0.16) * 2.0) + max(0.0, (82.0 - air_health) / 30.0)
        service_pen = (
            max(0.0, self.queue_days - 1.2) * 0.008
            + max(0.0, self.repair_delay_days - 1.2) * 0.008
            + unrest * 0.015
        )

        # Rival builds new reactors/electrolysis/berths slowly (<= +3%/yr) only when Ceres is pricier
        total_calls_wt = sum(sc.calls_per_year for sc in DEFAULT_SHIP_CLASSES)
        any_cheaper = False
        cur_lost_share = 0.0
        for sc in DEFAULT_SHIP_CLASSES:
            detour_add, _sw = RIVAL_ROUTE_ECONOMICS.get(sc.id, (None, 0.0))
            if detour_add is not None and (prop_price > self.rival_fuel_cost + detour_add or service_pen > 0.02):
                any_cheaper = True
            cur_lost_share += (1.0 - min(1.0, self.traffic_share.get(sc.id, 1.0))) * (sc.calls_per_year / total_calls_wt)
        if any_cheaper:
            self.rival_capacity_share = round(min(0.45, self.rival_capacity_share + 0.0025), 4)
        # Aggregate fuel pressure signal reported to Council/Occator
        min_rival_delivered = self.rival_fuel_cost + 5.0
        self.rival_fuel_pressure = round(
            max(0.0, (prop_price - min_rival_delivered) / max(1.0, min_rival_delivered)) * 0.5 + service_pen,
            4,
        )

        # Weighted cap: rival can take at most rival_capacity_share of total Ceres calls
        spare_rival = max(0.0, self.rival_capacity_share - cur_lost_share)
        for sc in DEFAULT_SHIP_CLASSES:
            cur = self.traffic_share.get(sc.id, 1.0)
            detour_add, sw_rate = RIVAL_ROUTE_ECONOMICS.get(sc.id, (None, 0.0))
            if detour_add is None:
                # Water tankers loading Ceres ice have no alternative fuel stop
                self.traffic_share[sc.id] = 1.0
                continue
            delivered_rival = self.rival_fuel_cost + detour_add
            fuel_adv = (prop_price - delivered_rival) / max(1.0, delivered_rival)
            if (fuel_adv > 0.0 or service_pen > 0.015) and spare_rival > 0.0:
                want_drop = min(sw_rate, max(0.0, fuel_adv * 0.06) + service_pen * 0.4)
                # Respect rival's remaining built capacity
                wt = sc.calls_per_year / total_calls_wt
                max_drop_cap = spare_rival / max(0.01, wt)
                drop = min(want_drop, max_drop_cap)
                self.traffic_share[sc.id] = round(max(0.55, cur - drop), 4)
                spare_rival = max(0.0, spare_rival - drop * wt)
            else:
                # Gradually win contracts back when Ceres undercuts rival + detour
                win = min(0.008, (1.0 - cur) * 0.06) if cur < 1.0 else (0.002 if prop_price < self.rival_fuel_cost else 0.0)
                self.traffic_share[sc.id] = round(min(1.12, cur + win), 4)

        # Port adaptation before failure: discount berths/cargo up to -15% when traffic falls
        avg_sh = self.avg_traffic_share()
        self.berth_discount = round(max(0.85, min(1.0, 0.85 + 0.15 * (avg_sh / 0.92))), 3)

        self.last_calls_month = self.calls_month
        self.calls_month = 0
        return avg_sh

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PortTrafficState":
        return cls(**data)


def ship_classes_baseline_totals(scale: float = 1.0) -> dict[str, Any]:
    calls = sum(sc.calls_per_year * scale for sc in DEFAULT_SHIP_CLASSES)
    fleet = sum(sc.implied_fleet(scale) for sc in DEFAULT_SHIP_CLASSES)
    crew = sum(sc.implied_fleet(scale) * sc.crew for sc in DEFAULT_SHIP_CLASSES)
    prop_t = sum(sc.calls_per_year * scale * sc.prop_t for sc in DEFAULT_SHIP_CLASSES)
    water_t = sum(sc.calls_per_year * scale * sc.water_t for sc in DEFAULT_SHIP_CLASSES) + DEFAULT_MARS_EARTH_WATER_DAILY * 365 * scale
    return {
        "calls_per_year": round(calls),
        "calls_per_day": round(calls / 365.0, 1),
        "fleet_ships": fleet,
        "active_crew": crew,
        "propellant_t_year": round(prop_t),
        "water_t_year": round(water_t),
        "propellant_t_day": round(prop_t / 365.0),
        "water_t_day": round(water_t / 365.0),
    }
