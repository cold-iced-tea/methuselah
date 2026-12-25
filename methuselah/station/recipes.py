"""Single-source production recipes shared by planning, execution, and audit.

Rule 1: One recipe per process, used by both planning and running. Output is
strictly limited by the scarcest input. No floors allow production without inputs.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Recipe:
    """Exact whole-integer batch recipe for one physical process."""

    id: str
    producer: str
    output_good: str
    output_qty: int
    inputs: dict[str, int]        # physical goods consumed per batch (excludes power & shifts)
    power_mwh: int                # electrical MWh required per batch (0 for power_generation)
    worker_shifts: int            # worker-shifts required per batch
    waste_heat_mwh: int = 0       # thermal MWh_th produced per batch
    byproduct_vented: dict[str, int] | None = None  # mass accounted as vented gas (e.g. H2)
    source: str = ""


# All Stage 1 physical processes. Every ratio is exact integer math.
RECIPES: dict[str, Recipe] = {
    "power_generation": Recipe(
        id="power_generation",
        producer="ceres-power",
        output_good="power",
        output_qty=219,               # 25 g fuel -> 219 MWh exact (1,000 kg = 8,760,000 MWh = 1 GW-yr)
        inputs={"reactor_fuel": 25, "parts": 1},
        power_mwh=0,
        worker_shifts=4,              # 0.50 FTE/MW across 7x4 GW parks (EPA Table 16)
        waste_heat_mwh=438,           # 2.0 MWh_th waste heat per 1.0 MWh_e (checks/ships.md)
        source="checks/ceres.md (1 t/GW-yr breeder), checks/ships.md (2 GWth/GWe), checks/work.md (EPA Table 16)",
    ),
    "ice_melting": Recipe(
        id="ice_melting",
        producer="polar-ice",
        output_good="water",
        output_qty=100,               # 100 t polar water ice -> 100 t liquid water
        inputs={"ice": 100, "parts": 1},
        power_mwh=30,                 # 0.30 MWh/t (0.16 pure melt + 0.14 rock gangue heating)
        worker_shifts=3,              # 33.3 t/shift (checks/work.md LBNL 26-74 t/shift)
        source="checks/ceres.md (polar >50 lat), checks/ships.md (0.16 melt + rock gangue), checks/work.md",
    ),
    "propellant_electrolysis": Recipe(
        id="propellant_electrolysis",
        producer="propellant-plant",
        output_good="propellant",
        output_qty=50,                # 50 t liquid water -> 50 t cryo LOX/LH2 (exact 1:1 mass)
        inputs={"water": 50, "parts": 1},
        power_mwh=325,                # 6.50 MWh/t incremental (electrolysis + cryo liquefaction; no melt double-count)
        worker_shifts=3,              # 16.7 t/shift automated electrolysis/cryo
        source="checks/ships.md (6.0-7.5 MWh/t split+liquefy, central 6.5 MWh/t)",
    ),
    "oxygen_generation": Recipe(
        id="oxygen_generation",
        producer="air-plant",
        output_good="oxygen",
        output_qty=8,                 # 9 t water -> 8 t O2 + 1 t H2 vented (exact 1.125 vs 1.126 stoichiometry)
        inputs={"water": 9, "parts": 2},
        power_mwh=50,                 # 5.56 MWh/t H2O gaseous electrolysis
        worker_shifts=10,
        byproduct_vented={"hydrogen": 1},
        source="checks/life.md (BVAD 2022 0.895 kg O2/p/d), checks/ships.md (5.5 MWh/t electrolysis)",
    ),
    "air_scrubbing": Recipe(
        id="air_scrubbing",
        producer="air-plant",
        output_good="air_service",    # non-storable daily service: 10,000 person-days scrubbed
        output_qty=10_000,
        inputs={"parts": 15},
        power_mwh=160,                # 0.016 MWh/p/d -> 24,000 MWh/d (1.00 GW) for 1.5M residents
        worker_shifts=50,             # 7,500 shifts/d for 1.5M residents
        source="port-paper-check.md (1.0 GW scrubbing), checks/life.md, checks/work.md",
    ),
    "habitat_heating": Recipe(
        id="habitat_heating",
        producer="ring-housing",
        output_good="heat_service",   # non-storable daily service: 15,000 person-days heated + water loop
        output_qty=15_000,
        inputs={"water": 100, "parts": 120},  # 10,000 t/d makeup = 2% loss of 333 L/p/d
        power_mwh=300,                # 0.020 MWh/p/d -> 30,000 MWh/d (1.25 GW) essential heat/lighting
        worker_shifts=320,            # 32,000 shifts/d for 1.5M residents
        source="checks/life.md (98% water recycling of 333 L/p/d), buried spinning cavern heat",
    ),
    "vat_food": Recipe(
        id="vat_food",
        producer="ceres-vats",
        output_good="food",
        output_qty=2_000,             # 2,000 meals (1,250 kcal each)
        inputs={"water": 2, "parts": 1},
        power_mwh=32,                 # 16 MWh/1,000 meals -> 48,000 MWh/d (2.00 GW) for 3M meals/d
        worker_shifts=18,             # 27,000 shifts/d for 3M meals/d
        source="checks/life.md (Leger et al. 2021 SCP + 55% RNA filtration = 1.6-2.8 GW for 1.5M)",
    ),
    "workshop_fabrication": Recipe(
        id="workshop_fabrication",
        producer="belt-workshop-placeholder",
        output_good="workshop_unit",
        output_qty=10,                # 10 standardized ship/stock-parts assemblies
        inputs={"water": 2, "parts": 100},
        power_mwh=120,                # 75,600 MWh/d (3.15 GW) at 630 batches/d
        worker_shifts=1_000,          # 630,000 workers at 630 batches/d (Stage 5 placeholder)
        source="Stage 5 placeholder: fixed outside order book for Belt shipbuilding & stock parts",
    ),
}

# One visiting ship class service requirements (per 1 completed call)
SHIP_CALL_RECIPE = Recipe(
    id="ship_call",
    producer="port-yard",
    output_good="ship_call_service",
    output_qty=1,
    inputs={"propellant": 870, "water": 1_100, "parts": 120},
    power_mwh=285,
    worker_shifts=250,
    source="docs/port-paper-check.md & checks/work.md (~63 calls/d: 20M t/yr prop, 25.3M t/yr water)",
)


def feasible_batches(
    recipe: Recipe,
    desired_batches: int,
    stocks: dict[str, int],
    available_power_mwh: int,
    available_shifts: int,
    hardware_cap_batches: int | None = None,
) -> tuple[int, str | None]:
    """Return (max_feasible_batches, bottleneck_name) strictly limited by scarcest input.

    Zero floors: if any required input, power, shift, or hardware cap is 0,
    output is strictly 0. Used identically by planning and runtime.
    """
    if desired_batches <= 0:
        return 0, None

    best = desired_batches
    bottleneck: str | None = None

    if hardware_cap_batches is not None and hardware_cap_batches < best:
        best = max(0, hardware_cap_batches)
        bottleneck = "hardware_capacity"

    if recipe.worker_shifts > 0:
        by_shifts = max(0, available_shifts) // recipe.worker_shifts
        if by_shifts < best:
            best = by_shifts
            bottleneck = "worker_shifts"

    if recipe.power_mwh > 0:
        by_power = max(0, available_power_mwh) // recipe.power_mwh
        if by_power < best:
            best = by_power
            bottleneck = "power"

    for good_id, per_batch in recipe.inputs.items():
        if per_batch <= 0:
            continue
        avail = max(0, stocks.get(good_id, 0))
        by_good = avail // per_batch
        if by_good < best:
            best = by_good
            bottleneck = good_id

    return best, bottleneck


def recipe_inputs_for_batches(recipe: Recipe, batches: int) -> dict[str, int]:
    """Exact physical good inputs required for `batches`."""
    if batches <= 0:
        return {g: 0 for g in recipe.inputs}
    return {g: qty * batches for g, qty in recipe.inputs.items()}


def recipe_unit_replacement_cost(
    recipe: Recipe,
    input_prices: dict[str, int],
    power_price: int,
    wage_per_shift: int,
) -> int:
    """Current replacement cost per 1 unit of output (rounded up to integer scrip)."""
    batch_cost = recipe.power_mwh * power_price + recipe.worker_shifts * wage_per_shift
    for g, qty in recipe.inputs.items():
        batch_cost += qty * input_prices.get(g, 0)
    return (batch_cost + recipe.output_qty - 1) // recipe.output_qty
