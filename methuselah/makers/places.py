"""Data-driven place definitions (Earth first; additional places added purely as data)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class MaterialSupply:
    unit_cost_per_kg: float
    accessibility: float  # 0.1 to 1.0 (Aurora-style)
    annual_supply_kg: float

    def effective_cost_per_kg(self) -> float:
        """Lower accessibility raises effective extraction cost."""
        acc = max(0.1, min(1.0, self.accessibility))
        return self.unit_cost_per_kg / acc

    def to_dict(self) -> dict[str, Any]:
        return {
            "unit_cost_per_kg": self.unit_cost_per_kg,
            "accessibility": self.accessibility,
            "annual_supply_kg": self.annual_supply_kg,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MaterialSupply":
        return cls(
            unit_cost_per_kg=float(data["unit_cost_per_kg"]),
            accessibility=float(data["accessibility"]),
            annual_supply_kg=float(data["annual_supply_kg"]),
        )


@dataclass
class PlaceSpec:
    place_id: str
    name: str
    gravity_m_s2: float
    delivered_cost_per_kg: float  # cost to deliver 1 kg from this place to orbital/remote demand
    power_cost_per_kwh: float
    local_materials: dict[str, MaterialSupply]
    labour_hourly_rates: dict[str, float]
    blocs_present: tuple[str, ...] = ("bloc-1", "bloc-2", "bloc-3")

    def to_dict(self) -> dict[str, Any]:
        return {
            "place_id": self.place_id,
            "name": self.name,
            "gravity_m_s2": self.gravity_m_s2,
            "delivered_cost_per_kg": self.delivered_cost_per_kg,
            "power_cost_per_kwh": self.power_cost_per_kwh,
            "local_materials": {k: v.to_dict() for k, v in self.local_materials.items()},
            "labour_hourly_rates": dict(self.labour_hourly_rates),
            "blocs_present": list(self.blocs_present),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PlaceSpec":
        return cls(
            place_id=str(data["place_id"]),
            name=str(data["name"]),
            gravity_m_s2=float(data["gravity_m_s2"]),
            delivered_cost_per_kg=float(data["delivered_cost_per_kg"]),
            power_cost_per_kwh=float(data["power_cost_per_kwh"]),
            local_materials={k: MaterialSupply.from_dict(v) for k, v in data["local_materials"].items()},
            labour_hourly_rates={k: float(v) for k, v in data["labour_hourly_rates"].items()},
            blocs_present=tuple(data.get("blocs_present", ("bloc-1", "bloc-2", "bloc-3"))),
        )


@dataclass
class PlaceState:
    """Dynamic activity state of a place; drives organic tender demand."""

    place_id: str
    launches_per_year: float
    station_crew: float
    mine_tonnes_per_year: float
    habitat_homes: float
    delivered_cost_per_kg: float
    power_cost_per_kwh: float
    labour_multiplier: float = 1.0
    demand_growth_rate: float = 0.05
    launch_growth_rate: float = 0.08
    station_growth_rate: float = 0.10
    mine_growth_rate: float = 0.07
    habitat_growth_rate: float = 0.06
    bloc_tariffs: dict[str, float] = field(default_factory=dict)  # "buyer_bloc->maker_bloc": tariff fraction
    bloc_sanctions: set[str] = field(default_factory=set)  # "buyer_bloc->maker_bloc" barred

    def to_dict(self) -> dict[str, Any]:
        return {
            "place_id": self.place_id,
            "launches_per_year": self.launches_per_year,
            "station_crew": self.station_crew,
            "mine_tonnes_per_year": self.mine_tonnes_per_year,
            "habitat_homes": self.habitat_homes,
            "delivered_cost_per_kg": self.delivered_cost_per_kg,
            "power_cost_per_kwh": self.power_cost_per_kwh,
            "labour_multiplier": self.labour_multiplier,
            "demand_growth_rate": self.demand_growth_rate,
            "launch_growth_rate": self.launch_growth_rate,
            "station_growth_rate": self.station_growth_rate,
            "mine_growth_rate": self.mine_growth_rate,
            "habitat_growth_rate": self.habitat_growth_rate,
            "bloc_tariffs": dict(self.bloc_tariffs),
            "bloc_sanctions": sorted(self.bloc_sanctions),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PlaceState":
        return cls(
            place_id=str(data["place_id"]),
            launches_per_year=float(data["launches_per_year"]),
            station_crew=float(data["station_crew"]),
            mine_tonnes_per_year=float(data["mine_tonnes_per_year"]),
            habitat_homes=float(data["habitat_homes"]),
            delivered_cost_per_kg=float(data["delivered_cost_per_kg"]),
            power_cost_per_kwh=float(data["power_cost_per_kwh"]),
            labour_multiplier=float(data.get("labour_multiplier", 1.0)),
            demand_growth_rate=float(data.get("demand_growth_rate", 0.05)),
            launch_growth_rate=float(data.get("launch_growth_rate", 0.08)),
            station_growth_rate=float(data.get("station_growth_rate", 0.10)),
            mine_growth_rate=float(data.get("mine_growth_rate", 0.07)),
            habitat_growth_rate=float(data.get("habitat_growth_rate", 0.06)),
            bloc_tariffs={k: float(v) for k, v in data.get("bloc_tariffs", {}).items()},
            bloc_sanctions=set(data.get("bloc_sanctions", ())),
        )


def earth_place(delivered_cost_per_kg: float = 1800.0) -> PlaceSpec:
    """Default Earth specification (2030 baseline)."""
    return PlaceSpec(
        place_id="earth",
        name="Earth",
        gravity_m_s2=9.80665,
        delivered_cost_per_kg=delivered_cost_per_kg,
        power_cost_per_kwh=0.09,
        local_materials={
            "iron": MaterialSupply(unit_cost_per_kg=1.2, accessibility=0.95, annual_supply_kg=1e11),
            "nickel": MaterialSupply(unit_cost_per_kg=18.0, accessibility=0.80, annual_supply_kg=1e9),
            "aluminium": MaterialSupply(unit_cost_per_kg=3.0, accessibility=0.90, annual_supply_kg=5e10),
            "carbon": MaterialSupply(unit_cost_per_kg=22.0, accessibility=0.85, annual_supply_kg=1e9),
            "silicon": MaterialSupply(unit_cost_per_kg=14.0, accessibility=0.85, annual_supply_kg=5e9),
            "specialty_metals": MaterialSupply(unit_cost_per_kg=85.0, accessibility=0.65, annual_supply_kg=2e8),
            "polymers": MaterialSupply(unit_cost_per_kg=4.5, accessibility=0.95, annual_supply_kg=5e10),
            "water_ice": MaterialSupply(unit_cost_per_kg=0.05, accessibility=1.0, annual_supply_kg=1e12),
        },
        labour_hourly_rates={
            "fabrication": 48.0,
            "electronics": 72.0,
            "propulsion": 95.0,
            "robotics": 80.0,
            "life_support": 76.0,
            "general": 36.0,
        },
        blocs_present=("bloc-1", "bloc-2", "bloc-3"),
    )


def default_earth_state(delivered_cost_per_kg: float = 1800.0) -> PlaceState:
    """Initial 2030 activity state for Earth."""
    return PlaceState(
        place_id="earth",
        launches_per_year=180.0,
        station_crew=24.0,
        mine_tonnes_per_year=25_000.0,
        habitat_homes=18.0,
        delivered_cost_per_kg=delivered_cost_per_kg,
        power_cost_per_kwh=0.09,
        labour_multiplier=1.0,
        demand_growth_rate=0.05,
        launch_growth_rate=0.07,
        station_growth_rate=0.10,
        mine_growth_rate=0.08,
        habitat_growth_rate=0.07,
    )
